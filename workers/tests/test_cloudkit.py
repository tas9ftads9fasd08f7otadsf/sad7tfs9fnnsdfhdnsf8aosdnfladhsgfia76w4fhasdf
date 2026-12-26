import base64
import copy
import hashlib
import io
import json
import os
import subprocess
import tempfile
import unittest
import urllib.error
from contextlib import redirect_stdout
from unittest import mock

from load import worker

cloudkit = worker("deploy/cloudkit.py")


def region(name, ts=1, **extra):
    return dict(
        {
            "name": name,
            "bbox": [17, 48, 18, 49],
            "updated_ts": ts,
            "maps": {"base": {"download": "https://example.invalid/b", "size": 1}},
        },
        **extra,
    )


def catalog():
    return {
        "_updated_ts": 5,
        "slovensko": {
            "id": "slovakia",
            "name": "Slovakia",
            "updated_ts": 3,
            "maps": {"routing": {"download": "https://example.invalid/r"}},
            "regions": {
                "kosicky": region("Košický", id="slovakia-kosicky"),
                "presovsky": region("Prešovský", id="slovakia-presovsky"),
            },
        },
        "usa": {
            "id": "usa",
            "name": "United States",
            "regions": {
                "california": {
                    "id": "usa-california",
                    "name": "California",
                    "subregions": {"bay": region("Bay Area", id="usa-california-bay")},
                }
            },
        },
        "svet_ground": dict(region("World – ground"), id="world_ground"),
    }


class FakeCloud:
    """The records API over a dict, with change tags."""

    def __init__(self):
        self.records, self.calls, self.tag, self.before_modify = {}, [], 0, None
        self.files = {}

    def upload(self, record_name, data):
        self.files[record_name] = data
        return {"receipt": f"r-{record_name}", "size": len(data), "fileChecksum": "x"}

    def __call__(self, operation, payload):
        self.calls.append(operation)
        if operation == "lookup":
            out = []
            for asked in payload["records"]:
                record = self.records.get(asked["recordName"])
                out.append(
                    copy.deepcopy(record)
                    if record
                    else {"recordName": asked["recordName"], "serverErrorCode": "NOT_FOUND"}
                )
            return {"records": out}
        if self.before_modify:
            hook, self.before_modify = self.before_modify, None
            hook(self)
        out = []
        for op in payload["operations"]:
            record, name = op["record"], op["record"]["recordName"]
            have = self.records.get(name)
            if op["operationType"] == "forceDelete":
                self.records.pop(name, None)
                out.append({"recordName": name, "deleted": True})
                continue
            if (op["operationType"] == "create" and have) or (
                op["operationType"] == "update"
                and (not have or have["recordChangeTag"] != record.get("recordChangeTag"))
            ):
                out.append({"recordName": name, "serverErrorCode": "CONFLICT"})
                continue
            self.tag += 1
            self.records[name] = dict(copy.deepcopy(record), recordChangeTag=str(self.tag))
            out.append(self.records[name])
        return {"records": out}

    def field(self, name, field):
        return self.records[name]["fields"][field]["value"]


def quiet(call, *args, **kwargs):
    with redirect_stdout(io.StringIO()):
        return call(*args, **kwargs)


class Tree(unittest.TestCase):
    def test_every_depth_becomes_a_node_under_its_parent(self):
        tree = cloudkit.nodes(catalog())
        self.assertEqual(tree["root"]["children"], ["slovakia", "usa", "world_ground"])
        self.assertEqual(tree["usa-california-bay"]["parent"], "usa-california")
        self.assertEqual(tree["usa-california-bay"]["in"], "subregions")
        self.assertEqual(tree["slovakia-kosicky"]["key"], "kosicky")
        self.assertNotIn("regions", tree["slovakia"]["body"])

    def test_kinds(self):
        tree = cloudkit.nodes(catalog())
        self.assertEqual(tree["slovakia"]["kind"], "both")
        self.assertEqual(tree["usa"]["kind"], "group")
        self.assertEqual(tree["world_ground"]["kind"], "region")
        self.assertEqual(tree["slovakia-kosicky"]["kind"], "region")

    def test_an_id_twice_is_refused(self):
        twice = catalog()
        twice["slovensko"]["regions"]["presovsky"]["id"] = "slovakia-kosicky"
        with self.assertRaises(ValueError):
            cloudkit.nodes(twice)


class Publishing(unittest.TestCase):
    def test_the_first_publish_writes_everything_children_first(self):
        cloud = FakeCloud()
        writes, deletes = quiet(cloudkit.publish, catalog(), cloud, now=100)
        names = [w[0] for w in writes]
        self.assertEqual(len(names), 8)
        self.assertEqual(names[-1], "root")
        self.assertLess(names.index("usa-california-bay"), names.index("usa-california"))
        self.assertEqual(deletes, [])
        kids = json.loads(cloud.field("slovakia", "children"))
        self.assertEqual([k["id"] for k in kids], ["slovakia-kosicky", "slovakia-presovsky"])
        self.assertEqual(kids[0]["subtreeTs"], 100)
        body = json.loads(cloud.field("slovakia-kosicky", "body"))
        self.assertEqual((body["key"], body["held_in"], body["name"]), ("kosicky", "regions", "Košický"))

    def test_a_second_publish_writes_only_the_change_and_its_ancestors(self):
        cloud = FakeCloud()
        quiet(cloudkit.publish, catalog(), cloud, now=100)
        changed = catalog()
        changed["slovensko"]["regions"]["kosicky"]["updated_ts"] = 9
        writes, _ = quiet(cloudkit.publish, changed, cloud, now=200)
        self.assertEqual([w[0] for w in writes], ["slovakia-kosicky", "slovakia", "root"])
        self.assertEqual(cloud.field("usa", "subtreeTs"), 100)
        self.assertEqual(cloud.field("slovakia", "subtreeTs"), 200)
        self.assertEqual(json.loads(cloud.field("root", "children"))[0]["subtreeTs"], 200)

    def test_nothing_changed_writes_nothing(self):
        cloud = FakeCloud()
        quiet(cloudkit.publish, catalog(), cloud, now=100)
        writes, deletes = quiet(cloudkit.publish, catalog(), cloud, now=200)
        self.assertEqual((writes, deletes), ([], []))

    def test_a_delisted_region_goes_with_what_is_below_it(self):
        cloud = FakeCloud()
        quiet(cloudkit.publish, catalog(), cloud, now=100)
        smaller = catalog()
        del smaller["usa"]["regions"]["california"]
        _, deletes = quiet(cloudkit.publish, smaller, cloud, now=200)
        self.assertEqual(sorted(deletes), ["usa-california", "usa-california-bay"])
        self.assertNotIn("usa-california-bay", cloud.records)
        self.assertEqual(json.loads(cloud.field("usa", "children")), [])

    def test_a_record_changed_meanwhile_is_read_again(self):
        cloud = FakeCloud()
        quiet(cloudkit.publish, catalog(), cloud, now=100)
        changed = catalog()
        changed["slovensko"]["name"] = "Slovensko"

        def another_run(fake):
            fake.tag += 1
            fake.records["slovakia"]["recordChangeTag"] = str(fake.tag)

        cloud.before_modify = another_run
        quiet(cloudkit.publish, changed, cloud, now=200)
        self.assertEqual(cloud.field("slovakia", "name"), "Slovensko")
        self.assertEqual(cloud.calls.count("modify"), 3)

    def test_a_body_past_the_record_limit_goes_up_as_an_asset(self):
        cloud = FakeCloud()
        huge = catalog()
        huge["slovensko"]["regions"]["kosicky"]["translations"] = {"x": "a" * 2_000_000}
        quiet(cloudkit.publish, huge, cloud, now=100)
        self.assertEqual(cloud.field("slovakia-kosicky", "body"), "")
        self.assertEqual(cloud.field("slovakia-kosicky", "bodyFile")["receipt"], "r-slovakia-kosicky")
        body = json.loads(cloud.files["slovakia-kosicky"])
        self.assertEqual((body["key"], len(body["translations"]["x"])), ("kosicky", 2_000_000))
        self.assertNotIn("bodyFile", cloud.records["slovakia"]["fields"])

    def test_every_refused_record_is_named_with_its_reason(self):
        refuse = {"serverErrorCode": "ACCESS_DENIED", "reason": "CREATE operation not permitted"}
        operations = [cloudkit.write_operation(f"n{i}", {"body": "{}"}, None) for i in range(12)]
        answer = {"records": [dict(refuse, recordName=f"n{i}") for i in range(12)]}
        with self.assertRaises(RuntimeError) as raised:
            cloudkit.modify(lambda operation, payload: answer, operations)
        lines = str(raised.exception).splitlines()
        self.assertEqual(lines[0], "modify: CloudKit refused 12 of 12 records – ACCESS_DENIED ×12")
        self.assertEqual(lines[1], "  n0 (create): ACCESS_DENIED CREATE operation not permitted")
        self.assertEqual(lines[-1], "  … and 2 more")

    def test_children_past_the_record_limit_stop_the_publish(self):
        cloud = FakeCloud()
        wide = catalog()
        wide["usa"]["regions"] = {f"r{i}": region("R" * 200, id=f"usa-r{i}") for i in range(4000)}
        with self.assertRaisesRegex(ValueError, "usa"):
            quiet(cloudkit.publish, wide, cloud, now=100)
        self.assertEqual(cloud.records, {})


class NewCountries(unittest.TestCase):
    def test_a_new_country_starts_on_dev_only(self):
        cloud = FakeCloud()
        quiet(cloudkit.publish, catalog(), cloud, now=100)
        self.assertNotIn("features-beta", cloud.records)
        cloud.records["features-prod"] = {
            "recordName": "features-prod",
            "recordType": "AppFeatures",
            "recordChangeTag": "x",
            "fields": {"switches": {"value": '{"gallery": true}'}},
        }
        bigger = catalog()
        bigger["rakusko"] = {"id": "austria", "name": "Austria", "regions": {"wien": region("Wien", id="austria-wien")}}
        quiet(cloudkit.publish, bigger, cloud, now=200)
        self.assertEqual(json.loads(cloud.field("features-beta", "switches")), {"country:austria": False})
        self.assertEqual(
            json.loads(cloud.field("features-prod", "switches")), {"gallery": True, "country:austria": False}
        )
        self.assertNotIn("features-dev", cloud.records)

    def test_a_new_demo_range_starts_on_dev_only(self):
        # 806 a beta from before the app's demo rule would offer it to everyone
        demo = "mountains-lomnicky_stit_demo"
        cloud = FakeCloud()
        wide = catalog()
        wide["mountains"] = {
            "id": "mountains",
            "name": "Mountains",
            "ranges": {"tatry": region("Tatry", id="mountains-tatry")},
        }
        quiet(cloudkit.publish, wide, cloud, now=100)
        self.assertNotIn("features-beta", cloud.records)
        wide["mountains"]["ranges"]["stit-demo"] = region("Demo", id=demo)
        wide["mountains"]["ranges"]["fatra"] = region("Fatra", id="mountains-fatra")
        quiet(cloudkit.publish, wide, cloud, now=200)
        off = {f"country:{demo}": False}
        self.assertEqual(json.loads(cloud.field("features-beta", "switches")), off)
        self.assertEqual(json.loads(cloud.field("features-prod", "switches")), off)
        # switched on by an admin, it stays on
        cloud.records["features-beta"]["fields"]["switches"]["value"] = json.dumps({f"country:{demo}": True})
        wide["mountains"]["ranges"]["stit-demo"]["name"] = "Demo two"
        quiet(cloudkit.publish, wide, cloud, now=300)
        self.assertEqual(json.loads(cloud.field("features-beta", "switches")), {f"country:{demo}": True})

    def test_an_admin_switch_is_never_overwritten(self):
        cloud = FakeCloud()
        cloud.records["features-beta"] = {
            "recordName": "features-beta",
            "recordType": "AppFeatures",
            "recordChangeTag": "x",
            "fields": {"switches": {"value": '{"country:austria": true}'}},
        }
        with redirect_stdout(io.StringIO()):
            cloudkit.switch_off(cloud, ["austria"])
        self.assertEqual(json.loads(cloud.field("features-beta", "switches")), {"country:austria": True})
        self.assertEqual(json.loads(cloud.field("features-prod", "switches")), {"country:austria": False})


class Schema(unittest.TestCase):
    """778: Production takes no field its schema lacks."""

    def test_the_schema_holds_every_field_published(self):
        with open(os.path.join(os.path.dirname(cloudkit.__file__), "nakedearth-public.ckdb")) as handle:
            schema = handle.read()

        def record_type(name):
            block = schema.split(f"RECORD TYPE {name} (", 1)[1].split(");", 1)[0]
            return block, {line.split()[0].strip('"') for line in block.splitlines() if line.strip()}

        writes, _ = cloudkit.plan(cloudkit.nodes(catalog()), {}, 1)
        block, fields = record_type(cloudkit.TYPE)
        self.assertLessEqual(set(writes[0][1]) | {"bodyFile"}, fields)
        self.assertIn("switches", record_type("AppFeatures")[1])
        # everyone reads, only the publisher's role writes
        self.assertIn('GRANT READ TO "_world"', block)
        self.assertIn("GRANT READ, CREATE, WRITE TO Admin", block)
        self.assertNotIn("_icloud", schema)


class Requests(unittest.TestCase):
    def test_a_refused_request_says_where_it_went_and_what_apple_said(self):
        said = b'{"uuid":"u-1","reason":"Authentication failed","serverErrorCode":"AUTHENTICATION_FAILED"}'
        error = urllib.error.HTTPError("https://x", 401, "Unauthorized", {}, io.BytesIO(said))
        cloud = cloudkit.Cloud("kid", "/k", "production")
        with (
            mock.patch.object(cloudkit, "signed", return_value={}),
            mock.patch.object(cloudkit.urllib.request, "urlopen", side_effect=error),
        ):
            with self.assertRaises(RuntimeError) as raised:
                cloud("lookup", {"records": []})
        self.assertEqual(
            str(raised.exception),
            "lookup /database/1/iCloud.com.rikimaps.rikimaps.public/production/public/records/lookup: "
            f"HTTP 401 Unauthorized – {said.decode()} (try 1 of 3)",
        )

    def test_the_caller_is_a_signed_get(self):
        cloud = cloudkit.Cloud("kid", "/k", "development")
        answer = mock.MagicMock()
        answer.__enter__.return_value = io.BytesIO(b'{"userRecordName": "_abc"}')
        with (
            mock.patch.object(cloudkit, "signed", return_value={}) as signed,
            mock.patch.object(cloudkit.urllib.request, "urlopen", return_value=answer) as urlopen,
        ):
            self.assertEqual(cloudkit.caller_line(cloud), "CloudKit development: the key acts as iCloud user _abc")
        request = urlopen.call_args.args[0]
        self.assertEqual((request.get_method(), request.data), ("GET", None))
        self.assertEqual(
            signed.call_args.args[:2],
            ("/database/1/iCloud.com.rikimaps.rikimaps.public/development/public/users/caller", b""),
        )

    def test_an_unknown_caller_doesnt_stop_the_publish(self):
        cloud = mock.MagicMock(environment="production", side_effect=RuntimeError("caller: HTTP 401"))
        self.assertEqual(
            cloudkit.caller_line(cloud), "CloudKit production: the key acts as iCloud user unknown – caller: HTTP 401"
        )


class Signing(unittest.TestCase):
    def test_the_signature_verifies_with_the_public_key(self):
        with tempfile.TemporaryDirectory() as folder:
            private, public = os.path.join(folder, "k.pem"), os.path.join(folder, "p.pem")
            subprocess.run(
                ["openssl", "ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", private],
                check=True,
                capture_output=True,
            )
            subprocess.run(
                ["openssl", "ec", "-in", private, "-pubout", "-out", public], check=True, capture_output=True
            )
            body = b'{"records": []}'
            headers = cloudkit.signed(
                "/database/1/x/development/public/records/lookup", body, "kid", private, date="2026-10-30T10:00:00Z"
            )
            self.assertEqual(headers["X-Apple-CloudKit-Request-KeyID"], "kid")
            digest = base64.b64encode(hashlib.sha256(body).digest()).decode()
            message = os.path.join(folder, "m")
            signature = os.path.join(folder, "s")
            with open(message, "w") as out:
                out.write(f"2026-10-30T10:00:00Z:{digest}:/database/1/x/development/public/records/lookup")
            with open(signature, "wb") as out:
                out.write(base64.b64decode(headers["X-Apple-CloudKit-Request-SignatureV1"]))
            verified = subprocess.run(
                ["openssl", "dgst", "-sha256", "-verify", public, "-signature", signature, message], capture_output=True
            )
            self.assertEqual(verified.returncode, 0, verified.stdout)

    def test_a_key_the_secret_mangled_still_signs(self):
        with tempfile.TemporaryDirectory() as folder:
            sec1 = os.path.join(folder, "k.pem")
            subprocess.run(
                ["openssl", "ecparam", "-name", "prime256v1", "-genkey", "-out", sec1], check=True, capture_output=True
            )
            pkcs8 = subprocess.run(
                ["openssl", "pkcs8", "-topk8", "-nocrypt", "-in", sec1], check=True, capture_output=True
            ).stdout.decode()
            with open(sec1) as handle:
                sec1 = handle.read()

            def bare(pem):
                return "".join(ln for ln in pem.splitlines() if "-----" not in ln and ln)

            for secret in (
                sec1.replace("\n", "\\n"),
                sec1.replace("\n", " "),
                sec1.replace("\n", "\r\n"),
                f'"{pkcs8}"',
                bare(pkcs8),
                bare(sec1.split("-----END EC PARAMETERS-----")[1]),
            ):
                with mock.patch.dict(os.environ, {"CLOUDKIT_PRIVATE_KEY_DEVELOPMENT": secret, "CLOUDKIT_KEY_FILE": ""}):
                    path = cloudkit.key_file("development")
                try:
                    cloudkit.signed("/p", b"{}", "kid", path)
                finally:
                    os.remove(path)

    def test_a_key_openssl_refuses_says_why(self):
        with tempfile.NamedTemporaryFile("w", suffix=".pem") as broken:
            broken.write("not a key\n")
            broken.flush()
            with self.assertRaisesRegex(RuntimeError, "openssl can't sign with the CloudKit key: .+"):
                cloudkit.signed("/p", b"{}", "kid", broken.name)


class Main(unittest.TestCase):
    def test_without_a_key_nothing_is_published(self):
        # 491 unset means both environments, so neither may hold a key
        with mock.patch.dict(
            os.environ,
            {
                "CLOUDKIT_KEY_ID_PRODUCTION": "",
                "CLOUDKIT_PRIVATE_KEY_PRODUCTION": "",
                "CLOUDKIT_KEY_ID_DEVELOPMENT": "",
                "CLOUDKIT_PRIVATE_KEY_DEVELOPMENT": "",
                "CLOUDKIT_KEY_FILE": "",
                "CLOUDKIT_ENV": "",
            },
        ):
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(cloudkit.main(["maps.json"]), 0)
            self.assertIn("not published", out.getvalue())

    def test_each_environment_signs_with_its_own_key(self):
        keys = {
            "CLOUDKIT_KEY_ID_DEVELOPMENT": "dev-id",
            "CLOUDKIT_PRIVATE_KEY_DEVELOPMENT": "dev-key",
            "CLOUDKIT_KEY_ID_PRODUCTION": "prod-id",
            "CLOUDKIT_PRIVATE_KEY_PRODUCTION": "prod-key",
            "CLOUDKIT_KEY_FILE": "",
        }
        for environment, key_id, pem in (("production", "prod-id", "prod-key"), ("development", "dev-id", "dev-key")):
            with (
                mock.patch.dict(os.environ, dict(keys, CLOUDKIT_ENV=environment)),
                mock.patch.object(cloudkit, "pem_text", side_effect=lambda text: text),
                mock.patch.object(cloudkit, "caller_line", return_value="caller"),
                mock.patch.object(cloudkit, "publish") as publish,
                redirect_stdout(io.StringIO()),
            ):
                self.assertEqual(cloudkit.main(["maps.json"]), 0)
            cloud = publish.call_args.args[1]
            self.assertEqual((cloud.environment, cloud.key_id), (environment, key_id))
            with open(cloud.key_file) as handle:
                self.assertEqual(handle.read(), pem)
            os.remove(cloud.key_file)

    KEYS = {
        "CLOUDKIT_KEY_ID_DEVELOPMENT": "dev-id",
        "CLOUDKIT_PRIVATE_KEY_DEVELOPMENT": "dev-key",
        "CLOUDKIT_KEY_ID_PRODUCTION": "prod-id",
        "CLOUDKIT_PRIVATE_KEY_PRODUCTION": "prod-key",
        "CLOUDKIT_KEY_FILE": "",
    }

    def publish_with(self, env, side_effect=None):
        with (
            mock.patch.dict(os.environ, dict(self.KEYS, **env)),
            mock.patch.object(cloudkit, "pem_text", side_effect=lambda text: text),
            mock.patch.object(cloudkit, "caller_line", return_value="caller"),
            mock.patch.object(cloudkit, "publish", side_effect=side_effect) as publish,
            redirect_stdout(io.StringIO()) as out,
        ):
            code = cloudkit.main(["maps.json"])
        clouds = [call.args[1] for call in publish.call_args_list]
        for cloud in clouds:
            os.remove(cloud.key_file)
        return code, [(c.environment, c.key_id) for c in clouds], out.getvalue()

    def test_unpinned_publishes_to_both_production_first(self):
        # 491 an Xcode build reads development, which no build wrote: 15 of 43 nodes behind
        for value in ("", "both"):
            with self.subTest(value=value):
                code, clouds, _ = self.publish_with({"CLOUDKIT_ENV": value})
                self.assertEqual(code, 0)
                self.assertEqual(clouds, [("production", "prod-id"), ("development", "dev-id")])

    def test_a_refused_environment_doesnt_stop_the_other(self):
        # 491
        refused = [RuntimeError("modify x: ACCESS_DENIED"), None]
        code, clouds, out = self.publish_with({"CLOUDKIT_ENV": ""}, side_effect=refused)
        self.assertEqual(code, 1)
        self.assertEqual(clouds, [("production", "prod-id"), ("development", "dev-id")])
        self.assertIn("CloudKit development: iCloud.com.rikimaps.rikimaps.public has maps.json ✓", out)

    def test_an_unknown_environment_is_an_error(self):
        # 491
        with self.assertRaisesRegex(ValueError, "development, production or both"):
            cloudkit.targets("staging")

    def test_the_run_says_where_it_publishes_and_with_which_key(self):
        with tempfile.TemporaryDirectory() as folder:
            pem = os.path.join(folder, "k.pem")
            subprocess.run(
                ["openssl", "ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", pem],
                check=True,
                capture_output=True,
            )
            public = subprocess.run(
                ["openssl", "ec", "-in", pem, "-pubout"], check=True, capture_output=True, text=True
            ).stdout.splitlines()[1]
            env = {
                "CLOUDKIT_ENV": "production",
                "CLOUDKIT_KEY_ID_PRODUCTION": "0123456789abcdef",
                "CLOUDKIT_KEY_FILE": pem,
            }
            out = io.StringIO()
            with (
                mock.patch.dict(os.environ, env),
                mock.patch.object(cloudkit, "publish"),
                mock.patch.object(cloudkit, "caller_line", return_value="caller"),
                redirect_stdout(out),
            ):
                cloudkit.main(["maps.json", "--force"])
        line = out.getvalue().splitlines()[0]
        self.assertIn("CloudKit production: container iCloud.com.rikimaps.rikimaps.public", line)
        self.assertIn("key CLOUDKIT_KEY_ID_PRODUCTION …89abcdef", line)
        self.assertNotIn("01234567", line)
        self.assertIn(public, line)
        self.assertTrue(line.endswith("catalog maps.json, force"))

    def test_a_refusal_names_the_environment_and_what_to_check(self):
        env = {"CLOUDKIT_ENV": "production", "CLOUDKIT_KEY_ID_PRODUCTION": "kid", "CLOUDKIT_KEY_FILE": "/k"}
        refused = RuntimeError("modify x: ACCESS_DENIED CREATE operation not permitted")
        out = io.StringIO()
        with (
            mock.patch.dict(os.environ, env),
            mock.patch.object(cloudkit, "public_key", return_value="pub"),
            mock.patch.object(cloudkit, "publish", side_effect=refused),
            mock.patch.object(cloudkit, "caller_line", return_value="caller"),
            redirect_stdout(out),
        ):
            # 491 a refusal fails the run once both environments were tried
            self.assertEqual(cloudkit.main(["maps.json"]), 1)
        self.assertIn(
            "::error::CloudKit production: the account that created the Production key isn't in the "
            "Admin role of Production › Users",
            out.getvalue(),
        )

    def test_production_without_its_key_is_not_published(self):
        with mock.patch.dict(
            os.environ,
            {
                "CLOUDKIT_ENV": "production",
                "CLOUDKIT_KEY_ID_DEVELOPMENT": "dev-id",
                "CLOUDKIT_PRIVATE_KEY_DEVELOPMENT": "dev-key",
                "CLOUDKIT_KEY_FILE": "",
                "CLOUDKIT_KEY_ID_PRODUCTION": "",
                "CLOUDKIT_PRIVATE_KEY_PRODUCTION": "",
            },
        ):
            out = io.StringIO()
            with redirect_stdout(out):
                self.assertEqual(cloudkit.main(["maps.json"]), 0)
            self.assertIn("no CLOUDKIT_KEY_ID_PRODUCTION", out.getvalue())

    NAKED_EARTH = {
        "NAKEDEARTH_CLOUDKIT_KEY_ID_DEVELOPMENT": "nem-dev-id",
        "NAKEDEARTH_CLOUDKIT_PRIVATE_KEY_DEVELOPMENT": "nem-dev-key",
        "NAKEDEARTH_CLOUDKIT_KEY_ID_PRODUCTION": "nem-prod-id",
        "NAKEDEARTH_CLOUDKIT_PRIVATE_KEY_PRODUCTION": "nem-prod-key",
    }

    # 778 one run fills Riki Maps' container and NakedEarth's, each with its own keys
    def test_every_container_gets_the_catalog(self):
        code, clouds, out = self.publish_with(self.NAKED_EARTH)
        self.assertEqual(code, 0)
        self.assertEqual([key for _, key in clouds], ["prod-id", "nem-prod-id", "dev-id", "nem-dev-id"])
        for container in cloudkit.CONTAINERS:
            self.assertIn(f"CloudKit production: {container} has maps.json ✓", out)

    # 778 a container refused, or not set up yet, never keeps the other's catalog old
    def test_a_refused_container_doesnt_stop_the_other(self):
        refused = [None, RuntimeError("modify x: ACCESS_DENIED"), None, None]
        code, clouds, out = self.publish_with(self.NAKED_EARTH, side_effect=refused)
        self.assertEqual((code, len(clouds)), (1, 4))
        self.assertIn(f"::error::CloudKit production: {cloudkit.NAKED_EARTH}: ", out)
        code, clouds, out = self.publish_with({})
        self.assertEqual((code, len(clouds)), (0, 2))
        self.assertIn(f"{cloudkit.NAKED_EARTH} not published", out)

    # 778 the request and its signature name the container asked
    def test_a_request_goes_to_its_container(self):
        answer = mock.MagicMock()
        answer.__enter__.return_value = io.StringIO("{}")
        for container in cloudkit.CONTAINERS:
            cloud = cloudkit.Cloud("id", "/k", "production", container)
            with (
                mock.patch.object(cloudkit, "signed", return_value={}) as signed,
                mock.patch.object(cloudkit.urllib.request, "urlopen", return_value=answer) as opened,
            ):
                answer.__enter__.return_value = io.StringIO("{}")
                cloud("lookup", {"records": []})
            path = f"/database/1/{container}/production/public/records/lookup"
            self.assertEqual(signed.call_args.args[0], path)
            self.assertEqual(opened.call_args.args[0].full_url, cloudkit.HOST + path)

    def test_the_test_catalog_is_not_published(self):
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(cloudkit.main(["maps-test.json"]), 0)
        self.assertIn("not the app's catalog", out.getvalue())


if __name__ == "__main__":
    unittest.main()

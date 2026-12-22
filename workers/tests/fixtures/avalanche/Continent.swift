import Foundation
import MapsCoreShared

/// Item 2306: a coverage takes in or leaves out continents, read from their countries.
nonisolated public enum Continent: String, CaseIterable, Codable, Sendable {
    case europe
    case asia
    case africa
    case northAmerica = "north-america"
    case southAmerica = "south-america"
    case oceania
    case antarctica

    public var name: String {
        switch self {
        case .europe: tr("europe-continent-name", "Europe")
        case .asia: tr("asia-continent-name", "Asia")
        case .africa: tr("africa-continent-name", "Africa")
        case .northAmerica: tr("north-america-continent", "North America")
        case .southAmerica: tr("south-america-continent", "South America")
        case .oceania: tr("oceania-continent-name", "Oceania")
        case .antarctica: tr("antarctica-continent-name", "Antarctica")
        }
    }

    public var symbol: String {
        switch self {
        case .europe, .africa: "globe.europe.africa"
        case .asia, .oceania: "globe.asia.australia"
        case .northAmerica, .southAmerica: "globe.americas"
        case .antarctica: "snowflake"
        }
    }

    /// Wide enough for every country in it; online layers are drawn within it.
    public var box: GeoBox {
        switch self {
        case .europe: GeoBox(minLon: -32, minLat: 34, maxLon: 70, maxLat: 82)
        case .asia: GeoBox(minLon: 25, minLat: -12, maxLon: 180, maxLat: 82)
        case .africa: GeoBox(minLon: -26, minLat: -47, maxLon: 64, maxLat: 38)
        case .northAmerica: GeoBox(minLon: -180, minLat: 5, maxLon: -10, maxLat: 84)
        case .southAmerica: GeoBox(minLon: -93, minLat: -60, maxLon: -26, maxLat: 13)
        case .oceania: GeoBox(minLon: 110, minLat: -55, maxLon: 180, maxLat: 21)
        case .antarctica: GeoBox(minLon: -180, minLat: -90, maxLon: 180, maxLat: -55)
        }
    }

    /// ISO 3166-1 alpha-2 codes; Russia counts as Europe, Turkey as Asia.
    public var countries: [String] {
        let codes: String
        switch self {
        case .europe:
            codes = """
                AD AL AT AX BA BE BG BY CH CY CZ DE DK EE ES FI FO FR GB GG GI GR HR HU IE IM IS IT \
                JE LI LT LU LV MC MD ME MK MT NL NO PL PT RO RS RU SE SI SJ SK SM UA VA XK
                """
        case .asia:
            codes = """
                AE AF AM AZ BD BH BN BT CC CN CX GE HK ID IL IN IO IQ IR JO JP KG KH KP KR KW KZ LA \
                LB LK MM MN MO MV MY NP OM PH PK PS QA SA SG SY TH TJ TL TM TR TW UZ VN YE
                """
        case .africa:
            codes = """
                AO BF BI BJ BW CD CF CG CI CM CV DJ DZ EG EH ER ET GA GH GM GN GQ GW KE KM LR LS LY \
                MA MG ML MR MU MW MZ NA NE NG RE RW SC SD SH SL SN SO SS ST SZ TD TG TN TZ UG YT ZA \
                ZM ZW
                """
        case .northAmerica:
            codes = """
                AG AI AW BB BL BM BQ BS BZ CA CR CU CW DM DO GD GL GP GT HN HT JM KN KY LC MF MQ MS \
                MX NI PA PM PR SV SX TC TT US VC VG VI
                """
        case .southAmerica:
            codes = "AR BO BR CL CO EC FK GF GY PE PY SR UY VE"
        case .oceania:
            codes = "AS AU CK FJ FM GU KI MH MP NC NF NR NU NZ PF PG PN PW SB TK TO TV UM VU WF WS"
        case .antarctica:
            codes = "AQ BV GS HM TF"
        }
        return codes.split(separator: " ").map(String.init)
    }

    public static func of(country code: String) -> Self? { byCountry[code.uppercased()] }

    /// Every country some continent holds, each once.
    public static let everyCountry: [String] = allCases.flatMap(\.countries)

    private static let byCountry: [String: Self] = Dictionary(
        allCases.flatMap { continent in continent.countries.map { ($0, continent) } },
        uniquingKeysWith: { first, _ in first })
}

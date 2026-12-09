/**
 * Şehir ve ülke adlarını (Türkçe / İngilizce / yerel yazımlar) [boylam, enlem] koordinatlarına çevirir.
 */

function normalizeKey(val?: string | null): string {
  if (!val) return '';
  return val
    .trim()
    .toLowerCase()
    .replace(/ı/g, 'i')
    .replace(/ğ/g, 'g')
    .replace(/ü/g, 'u')
    .replace(/ş/g, 's')
    .replace(/ö/g, 'o')
    .replace(/ç/g, 'c')
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .replace(/\s+/g, ' ')
    .trim();
}

const CITY_COORDS: Record<string, [number, number]> = {
  // Türkiye
  istanbul: [28.9784, 41.0082],
  ankara: [32.8597, 39.9334],
  izmir: [27.1428, 38.4237],
  bursa: [29.0609, 40.1885],
  antalya: [30.7133, 36.8969],
  adana: [35.3213, 37.0],
  konya: [32.4846, 37.8746],
  gaziantep: [37.3833, 37.0662],
  eskisehir: [30.5256, 39.7767],
  kayseri: [35.4853, 38.7312],
  trabzon: [39.7168, 41.0027],
  kocaeli: [29.9406, 40.7654],
  gebze: [29.4307, 40.8028],
  mersin: [34.6415, 36.8121],
  mugla: [28.3665, 37.2153],
  bodrum: [27.4305, 37.0344],

  // İsviçre & Orta Avrupa
  zurih: [8.5417, 47.3769],
  zurich: [8.5417, 47.3769],
  cenevre: [6.1432, 46.2044],
  geneva: [6.1432, 46.2044],
  basel: [7.5886, 47.5596],
  bern: [7.4474, 46.948],
  lozan: [6.6323, 46.5197],
  lausanne: [6.6323, 46.5197],
  zug: [8.5155, 47.1662],
  lugano: [8.9511, 46.0037],
  munih: [11.582, 48.1351],
  munich: [11.582, 48.1351],
  munchen: [11.582, 48.1351],
  berlin: [13.405, 52.52],
  frankfurt: [8.6821, 50.1109],
  hamburg: [9.9937, 53.5511],
  koln: [6.9603, 50.9375],
  cologne: [6.9603, 50.9375],
  stuttgart: [9.1829, 48.7758],
  dusseldorf: [6.7735, 51.2277],
  viyana: [16.3738, 48.2082],
  vienna: [16.3738, 48.2082],
  prag: [14.4378, 50.0755],
  prague: [14.4378, 50.0755],
  varsova: [21.0122, 52.2297],
  warsaw: [21.0122, 52.2297],
  budapeste: [19.0402, 47.4979],
  budapest: [19.0402, 47.4979],

  // Batı & Kuzey Avrupa
  londra: [-0.1276, 51.5072],
  london: [-0.1276, 51.5072],
  manchester: [-2.2426, 53.4808],
  cambridge: [0.1218, 52.2053],
  oxford: [-1.2577, 51.752],
  edinburgh: [-3.1883, 55.9533],
  dublin: [-6.2603, 53.3498],
  paris: [2.3522, 48.8566],
  lyon: [4.8357, 45.764],
  amsterdam: [4.9041, 52.3676],
  rotterdam: [4.4777, 51.9244],
  eindhoven: [5.4697, 51.4416],
  bruksel: [4.3517, 50.8503],
  brussels: [4.3517, 50.8503],
  stockholm: [18.0686, 59.3293],
  oslo: [10.7522, 59.9139],
  kopenhag: [12.5683, 55.6761],
  copenhagen: [12.5683, 55.6761],
  helsinki: [24.9384, 60.1699],

  // Güney Avrupa
  milano: [9.19, 45.4642],
  milan: [9.19, 45.4642],
  roma: [12.4964, 41.9028],
  rome: [12.4964, 41.9028],
  madrid: [-3.7038, 40.4168],
  barselona: [2.1734, 41.3851],
  barcelona: [2.1734, 41.3851],
  lizbon: [-9.1393, 38.7223],
  lisbon: [-9.1393, 38.7223],
  atina: [23.7275, 37.9838],
  athens: [23.7275, 37.9838],

  // Kuzey Amerika
  'palo alto': [-122.143, 37.4419],
  'san francisco': [-122.4194, 37.7749],
  'san jose': [-121.8863, 37.3382],
  'mountain view': [-122.0838, 37.3861],
  'new york': [-74.006, 40.7128],
  manhattan: [-73.9712, 40.7831],
  brooklyn: [-73.9442, 40.6782],
  'los angeles': [-118.2437, 34.0522],
  seattle: [-122.3321, 47.6062],
  boston: [-71.0589, 42.3601],
  chicago: [-87.6298, 41.8781],
  austin: [-97.7431, 30.2672],
  washington: [-77.0369, 38.9072],
  miami: [-80.1918, 25.7617],
  toronto: [-79.3832, 43.6532],
  vancouver: [-123.1207, 49.2827],
  montreal: [-73.5673, 45.5017],

  // Orta Doğu, Asya & Pasifik
  dubai: [55.2708, 25.2048],
  'abu dabi': [54.3773, 24.4539],
  'abu dhabi': [54.3773, 24.4539],
  riyad: [46.6753, 24.7136],
  riyadh: [46.6753, 24.7136],
  doha: [51.531, 25.2854],
  kahire: [31.2357, 30.0444],
  cairo: [31.2357, 30.0444],
  'tel aviv': [34.7818, 32.0853],
  baku: [49.8671, 40.4093],
  tokyo: [139.6917, 35.6895],
  seul: [126.978, 37.5665],
  seoul: [126.978, 37.5665],
  pekin: [116.4074, 39.9042],
  beijing: [116.4074, 39.9042],
  sanghay: [121.4737, 31.2304],
  shanghai: [121.4737, 31.2304],
  singapur: [103.8198, 1.3521],
  singapore: [103.8198, 1.3521],
  'hong kong': [114.1694, 22.3193],
  mumbai: [72.8777, 19.076],
  bangalore: [77.5946, 12.9716],
  bengaluru: [77.5946, 12.9716],
  delhi: [77.209, 28.6139],
  bangkok: [100.5018, 13.7563],
  sidney: [151.2093, -33.8688],
  sydney: [151.2093, -33.8688],
  melbourne: [144.9631, -37.8136],

  // Güney Amerika & Afrika
  'sao paulo': [-46.6333, -23.5505],
  'rio de janeiro': [-43.1729, -22.9068],
  'buenos aires': [-58.3816, -34.6037],
  'mexico city': [-99.1332, 19.4326],
  johannesburg: [28.0473, -26.2041],
  'cape town': [18.4241, -33.9249],
};

const COUNTRY_COORDS: Record<string, [number, number]> = {
  turkiye: [35.2433, 38.9637],
  turkey: [35.2433, 38.9637],
  tr: [35.2433, 38.9637],
  abd: [-95.7129, 37.0902],
  usa: [-95.7129, 37.0902],
  us: [-95.7129, 37.0902],
  'united states': [-95.7129, 37.0902],
  amerika: [-95.7129, 37.0902],
  isvicre: [8.2275, 46.8182],
  switzerland: [8.2275, 46.8182],
  ch: [8.2275, 46.8182],
  ingiltere: [-1.1743, 52.3555],
  'birlesik krallik': [-1.1743, 52.3555],
  uk: [-1.1743, 52.3555],
  'united kingdom': [-1.1743, 52.3555],
  almanya: [10.4515, 51.1657],
  germany: [10.4515, 51.1657],
  de: [10.4515, 51.1657],
  fransa: [2.2137, 46.2276],
  france: [2.2137, 46.2276],
  italya: [12.5674, 41.8719],
  italy: [12.5674, 41.8719],
  ispanya: [-3.7492, 40.4637],
  spain: [-3.7492, 40.4637],
  hollanda: [5.2913, 52.1326],
  netherlands: [5.2913, 52.1326],
  belcika: [4.4699, 50.5039],
  belgium: [4.4699, 50.5039],
  isvec: [18.6435, 60.1282],
  sweden: [18.6435, 60.1282],
  norvec: [8.4689, 60.472],
  norway: [8.4689, 60.472],
  danimarka: [9.5018, 56.2639],
  denmark: [9.5018, 56.2639],
  avusturya: [14.5501, 47.5162],
  austria: [14.5501, 47.5162],
  polonya: [19.1451, 51.9194],
  poland: [19.1451, 51.9194],
  rusya: [105.3188, 61.524],
  russia: [105.3188, 61.524],
  kanada: [-106.3468, 56.1304],
  canada: [-106.3468, 56.1304],
  brezilya: [-51.9253, -14.235],
  brazil: [-51.9253, -14.235],
  arjantin: [-63.6167, -38.4161],
  argentina: [-63.6167, -38.4161],
  meksika: [-102.5528, 23.6345],
  mexico: [-102.5528, 23.6345],
  japonya: [138.2529, 36.2048],
  japan: [138.2529, 36.2048],
  'guney kore': [127.7669, 35.9078],
  'south korea': [127.7669, 35.9078],
  cin: [104.1954, 35.8617],
  china: [104.1954, 35.8617],
  hindistan: [78.9629, 20.5937],
  india: [78.9629, 20.5937],
  bae: [53.8478, 23.4241],
  uae: [53.8478, 23.4241],
  'suudi arabistan': [45.0792, 23.8859],
  'saudi arabia': [45.0792, 23.8859],
  azerbaycan: [47.5769, 40.1431],
  azerbaijan: [47.5769, 40.1431],
  avustralya: [133.7751, -25.2744],
  australia: [133.7751, -25.2744],
  singapur: [103.8198, 1.3521],
  singapore: [103.8198, 1.3521],
};

export function resolveLocationCoords(
  city?: string | null,
  country?: string | null
): [number, number] | null {
  const cKey = normalizeKey(city);
  if (cKey && CITY_COORDS[cKey]) {
    return CITY_COORDS[cKey];
  }
  if (cKey) {
    for (const [k, coords] of Object.entries(CITY_COORDS)) {
      if (cKey.includes(k) || k.includes(cKey)) {
        return coords;
      }
    }
  }

  const coKey = normalizeKey(country);
  if (coKey && COUNTRY_COORDS[coKey]) {
    return COUNTRY_COORDS[coKey];
  }
  if (coKey) {
    for (const [k, coords] of Object.entries(COUNTRY_COORDS)) {
      if (coKey.includes(k) || k.includes(coKey)) {
        return coords;
      }
    }
  }
  return null;
}

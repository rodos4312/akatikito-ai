/*CORE_START*/
var TendaCore = (function () {
  'use strict';

  /* =============================================================
     TENDA COURIER · TendaCore — καθαρός πυρήνας (χωρίς DOM).
     Deterministic RNG (seed) → ελέγξιμα/επαναλήψιμα tests.
     Ροή: tenders/bids → συμβόλαια → παραγγελίες → ανάθεση → tick
     → endDay (κόστη, ρήτρες, rivals, events) → save/load.
     ============================================================= */

  var DAY_MIN = 720;            // 08:00 -> 20:00
  var START_HOUR = 8;
  var SAVE_KEY = 'tenda-courier-save-v1';

  /* ---------------- ΠΕΡΙΟΧΕΣ (8) ---------------- */
  var REGIONS = [
    { id:'center',     name:'Κέντρο',              x:50, y:50, demand:1.00, traffic:1.30, price:1.15, unlock:1,  hubCost:4000,  rent:25,  color:'#4ea1ff',
      links:['suburbs','port','industrial','airport','hospital'] },
    { id:'suburbs',    name:'Προάστια',            x:16, y:22, demand:0.85, traffic:0.85, price:1.00, unlock:1,  hubCost:5000,  rent:30,  color:'#5ad48a',
      links:['center','mountain','industrial'] },
    { id:'port',       name:'Λιμάνι',              x:84, y:70, demand:0.90, traffic:1.00, price:0.85, unlock:3,  hubCost:8000,  rent:70,  color:'#f0b429',
      links:['center','islands','industrial'] },
    { id:'industrial', name:'Βιομηχανική Ζώνη',    x:14, y:78, demand:0.70, traffic:0.80, price:1.05, unlock:5,  hubCost:12000, rent:60,  color:'#c07bff',
      links:['center','suburbs','port','mountain'] },
    { id:'airport',    name:'Αεροδρόμιο',          x:88, y:16, demand:0.75, traffic:1.15, price:1.45, unlock:8,  hubCost:18000, rent:120, color:'#ff7b7b',
      links:['center','hospital'] },
    { id:'islands',    name:'Νησιωτικό Συγκρότημα',x:70, y:92, demand:0.65, traffic:0.95, price:1.30, unlock:10, hubCost:20000, rent:90,  color:'#4ecdc4',
      links:['port','hospital'], ferry:true },
    { id:'mountain',   name:'Ορεινή Ζώνη',         x:8,  y:44, demand:0.60, traffic:0.90, price:1.40, unlock:13, hubCost:24000, rent:100, color:'#a0e57c',
      links:['suburbs','industrial'] },
    { id:'hospital',   name:'Νοσοκομειακή Ζώνη',   x:50, y:92, demand:0.60, traffic:1.00, price:1.35, unlock:15, hubCost:26000, rent:150, color:'#7be0e0',
      links:['center','airport','islands'] }
  ];

  /* ---------------- ΚΕΝΤΡΑ ΔΙΑΝΟΜΗΣ (5) ---------------- */
  var HUB_TYPES = {
    micro:    { name:'Micro-hub',    cap:120,  sort:1.0, rent:25,  cost:4000,  unlock:1,  icon:'🏠' },
    standard: { name:'Standard hub', cap:400,  sort:1.5, rent:70,  cost:14000, unlock:4,  icon:'🏢' },
    crossdock:{ name:'Cross-dock',   cap:800,  sort:3.0, rent:120, cost:30000, unlock:6,  icon:'🔀' },
    mega:     { name:'Mega-hub',     cap:1200, sort:2.5, rent:180, cost:45000, unlock:7,  icon:'🏭' },
    island:   { name:'Island depot', cap:200,  sort:1.0, rent:60,  cost:18000, unlock:10, icon:'⛴', ferryOnly:true }
  };

  /* ---------------- ΣΤΟΛΟΣ (8) ---------------- */
  var VEHICLES = {
    bike:     { name:'Ποδήλατο',        speed:1.00, cap:2,  price:400,   upkeep:3,   lease:60,   unlock:1,  icon:'🚲', centerOnly:true },
    ebike:    { name:'E-bike',          speed:1.30, cap:3,  price:1200,  upkeep:6,   lease:150,  unlock:1,  icon:'🛴' },
    scooter:  { name:'Μηχανάκι',        speed:1.80, cap:4,  price:3000,  upkeep:14,  lease:340,  unlock:2,  icon:'🛵' },
    van:      { name:'Van',             speed:1.50, cap:12, price:9000,  upkeep:38,  lease:900,  unlock:4,  icon:'🚐' },
    coldvan:  { name:'Ψυγείο',          speed:1.40, cap:8,  price:16000, upkeep:60,  lease:1500, unlock:6,  icon:'🚚' },
    truck:    { name:'Φορτηγό',         speed:1.10, cap:40, price:28000, upkeep:95,  lease:2400, unlock:9,  icon:'🚛' },
    drone:    { name:'Drone',           speed:3.00, cap:1,  price:22000, upkeep:25,  lease:1900, unlock:10, icon:'🛸', noRain:true },
    ferry:    { name:'Ferry shuttle',   speed:1.20, cap:60, price:35000, upkeep:110, lease:3000, unlock:10, icon:'⛴', ferryOnly:true }
  };

  /* ---------------- ΤΥΠΟΙ ΠΑΡΑΓΓΕΛΙΩΝ (8) ---------------- */
  var ORDER_TYPES = {
    standard: { name:'Standard',    sla:1440, mult:1.0, weight:[1,2],  req:null,   icon:'📦' },
    express:  { name:'Express',     sla:240,  mult:1.6, weight:[1,2],  req:'veh',  icon:'⚡' },
    samehour: { name:'Same-Hour',   sla:60,   mult:2.8, weight:[1,1],  req:'fast', icon:'⏱' },
    fragile:  { name:'Εύθραυστο',   sla:480,  mult:1.4, weight:[1,2],  req:'van',  icon:'🥂' },
    cold:     { name:'Cold-Chain',  sla:180,  mult:2.2, weight:[1,3],  req:'cold', icon:'❄' },
    bulk:     { name:'Bulk/Pallet', sla:1440, mult:1.2, weight:[6,14], req:'bulk', icon:'🧱' },
    cod:      { name:'Αντικαταβολή',sla:1440, mult:1.3, weight:[1,2],  req:null,   icon:'💵' },
    ret:      { name:'Επιστροφή',   sla:2880, mult:0.8, weight:[1,2],  req:null,   icon:'↩' }
  };

  /* ---------------- EXTRAS ΠΡΟΣΦΟΡΑΣ ---------------- */
  var EXTRAS = {
    tracking:  { name:'Live tracking', cost:3, score:0.06 },
    insurance: { name:'Ασφάλιση',      cost:4, score:0.05 },
    saturday:  { name:'Παράδοση Σάβ.', cost:5, score:0.04 },
    cold:      { name:'Cold-chain',    cost:6, score:0.05 }
  };

  /* ---------------- ΑΝΑΒΑΘΜΙΣΕΙΣ (3 κλάδοι) ---------------- */
  var UPGRADES = [
    { id:'sorting',   branch:'A', name:'Sorting Hub',          cost:2500,  days:2, req:null,       desc:'+2 χωρητικότητα σε όλα τα οχήματα' },
    { id:'autosort',  branch:'A', name:'Αυτόματη Διαλογή',     cost:6000,  days:3, req:'sorting',  desc:'-25% χρόνος φόρτωσης' },
    { id:'microful',  branch:'A', name:'Micro-fulfillment',    cost:12000, days:4, req:'autosort', desc:'-10% χρόνος διαδρομής' },
    { id:'robot',     branch:'A', name:'Robot Warehouse',      cost:26000, days:5, req:'microful', desc:'-15% χρόνος διαδρομής' },
    { id:'tracking',  branch:'B', name:'Tracking App',         cost:2000,  days:1, req:null,       desc:'+0.15 φήμη/ημέρα' },
    { id:'routeai',   branch:'B', name:'Route Optimizer AI',   cost:7000,  days:3, req:'tracking', desc:'-15% χρόνος διαδρομής' },
    { id:'dynprice',  branch:'B', name:'Dynamic Pricing',      cost:11000, days:3, req:'routeai',  desc:'+8% έσοδα' },
    { id:'predict',   branch:'B', name:'Predictive Demand',    cost:18000, days:4, req:'dynprice', desc:'+15% όγκος παραγγελιών' },
    { id:'dronelane', branch:'B', name:'Drone Corridor',       cost:30000, days:5, req:'predict',  desc:'Ξεκλειδώνει Drone' },
    { id:'portal',    branch:'C', name:'Customer Portal',      cost:1800,  days:1, req:null,       desc:'+0.10 φήμη/ημέρα' },
    { id:'loyalty',   branch:'C', name:'Loyalty Program',      cost:5500,  days:2, req:'portal',   desc:'+10% έσοδα' },
    { id:'b2bteam',   branch:'C', name:'B2B Sales Team',       cost:10000, days:3, req:'loyalty',  desc:'+1 tender/ημέρα, +bid score' },
    { id:'franchise', branch:'C', name:'Franchise',            cost:20000, days:4, req:'b2bteam',  desc:'+250/ημέρα παθητικό' },
    { id:'intl',      branch:'C', name:'Διεθνής Επέκταση',     cost:45000, days:6, req:'franchise',desc:'+20% σε όλα τα έσοδα' }
  ];

  /* ---------------- ΑΝΤΑΓΩΝΙΣΤΕΣ (4) ---------------- */
  var RIVAL_DEFS = [
    { id:'taxi',   name:'Ταχυ-Πόλη',     color:'#ff6b6b', rep:45, price:0.78, aggr:1.20, strength:1.00, home:'center' },
    { id:'prime',  name:'PrimeBox',      color:'#4ea1ff', rep:74, price:1.28, aggr:0.80, strength:1.10, home:'airport' },
    { id:'mega',   name:'MegaLogistics', color:'#b0b0b0', rep:62, price:1.00, aggr:0.50, strength:1.45, home:'industrial' },
    { id:'nisio',  name:'Νησιώτης',      color:'#5ad48a', rep:55, price:0.92, aggr:0.90, strength:0.80, home:'islands' }
  ];

  /* ---------------- EVENTS ---------------- */
  var EVENT_DEFS = [
    { id:'storm',        name:'Κακοκαιρία',              desc:'+40% χρόνος διαδρομής, drones καθηλωμένα', days:2 },
    { id:'fuel',         name:'Απεργία καυσίμων',        desc:'Καύσιμα ×2', days:3 },
    { id:'blackfriday',  name:'Black Friday',            desc:'Ζήτηση ×2.5, SLA πιο αυστηρό', days:2 },
    { id:'roadworks',    name:'Έργα δρόμων',             desc:'Μία περιοχή +50% χρόνος', days:5 },
    { id:'ferrystrike',  name:'Απεργία ferry',           desc:'Νησιά αποκλεισμένα', days:3 },
    { id:'viral',        name:'Viral review',            desc:'Φήμη ±10', days:1 },
    { id:'poach',        name:'Προσφορά ανταγωνιστή',    desc:'Χάνεις διανομέα ή πληρώνεις αύξηση', days:1 },
    { id:'audit',        name:'Έλεγχος / πρόστιμο',      desc:'Κόστος αν λείπουν άδειες', days:1 },
    { id:'publictender', name:'Μεγάλος δημόσιος διαγωνισμός', desc:'Tender 30 ημερών, μεγάλο cash', days:1 }
  ];

  /* ---------------- ΚΑΙΡΟΣ ΗΜΕΡΑΣ ---------------- */
  var WEATHER = {
    clear: { id:'clear', name:'Καθαρός', icon:'☀️', delay:0,    desc:'Κανονικές παραδόσεις' },
    rain:  { id:'rain',  name:'Βροχή',   icon:'🌧️', delay:0.20, desc:'+20% χρόνος παράδοσης' },
    snow:  { id:'snow',  name:'Χιόνι',   icon:'❄️', delay:0.40, desc:'+40% χρόνος παράδοσης' }
  };
  var WEATHER_ODDS = [
    { id:'clear', w:0.55 },
    { id:'rain',  w:0.30 },
    { id:'snow',  w:0.15 }
  ];

  var LEVEL_XP = [0,120,300,560,940,1480,2200,3150,4400,6050,8200,11000,14600,19200,25000];

  var NAMES = ['Γιώργος','Μαρία','Νίκος','Ελένη','Κώστας','Σοφία','Δημήτρης','Άννα',
    'Πέτρος','Ιωάννα','Βασίλης','Κατερίνα','Αλέξης','Δέσποινα','Θανάσης','Χριστίνα',
    'Μανώλης','Ειρήνη','Στέλιος','Φωτεινή','Παναγιώτης','Αγγελική','Χρήστος','Μαρίνα'];

  var TENDER_CLIENTS = [
    { name:'e-Shop Ηλεκτρονικά ΑΕ',  type:'standard', vol:[40,90],  days:[10,20] },
    { name:'Φαρμακαποθήκη Κρήτης',   type:'cold',     vol:[20,50],  days:[14,30] },
    { name:'Γαλακτοκομικά Βορρά',    type:'cold',     vol:[30,70],  days:[14,25] },
    { name:'Ανθοπωλεία Πόλης',       type:'express',  vol:[25,60],  days:[7,14] },
    { name:'Βιβλιοχαρτεμπορική',     type:'bulk',     vol:[15,40],  days:[20,30] },
    { name:'Νοσοκομείο Αγ. Νικόλαος',type:'samehour', vol:[10,30],  days:[14,30] },
    { name:'Έπιπλα & Διακόσμηση',    type:'bulk',     vol:[10,25],  days:[14,25] },
    { name:'Καφεκοπτεία Αιγαίου',    type:'standard', vol:[30,80],  days:[10,20] },
    { name:'Οπτικά & Οπτική',        type:'fragile',  vol:[15,35],  days:[10,20] },
    { name:'Δήμος — Κοινωνική Μέριμνα', type:'standard', vol:[50,120], days:[20,30] }
  ];

  /* ---------------- utils ---------------- */
  function clamp(v, a, b) { return v < a ? a : (v > b ? b : v); }
  function round2(v) { return Math.round(v * 100) / 100; }
  function rnd(S) { S.rngState = (S.rngState * 1664525 + 1013904223) >>> 0; return S.rngState / 4294967296; }
  function rndInt(S, a, b) { return a + Math.floor(rnd(S) * (b - a + 1)); }
  function rndF(S, a, b) { return a + rnd(S) * (b - a); }
  function pick(S, arr) { return arr[Math.floor(rnd(S) * arr.length)]; }
  function chance(S, p) { return rnd(S) < p; }
  function uid(S) { return S.nextId++; }
  function regionById(id) { for (var i = 0; i < REGIONS.length; i++) if (REGIONS[i].id === id) return REGIONS[i]; return REGIONS[0]; }
  function dist(a, b) { var dx = a.x - b.x, dy = a.y - b.y; return Math.sqrt(dx * dx + dy * dy); }
  function absOf(S) { return (S.day - 1) * DAY_MIN + S.time; }
  function has(S, id) { return !!(S.upgrades[id] && S.upgrades[id].status === 'done'); }
  function hasHub(S, rid) { for (var i = 0; i < S.hubs.length; i++) if (S.hubs[i].region === rid) return true; return false; }
  function hubOf(S, rid) { for (var i = 0; i < S.hubs.length; i++) if (S.hubs[i].region === rid) return S.hubs[i]; return null; }
  function unlockedRegions(S) { return REGIONS.filter(function (r) { return r.unlock <= S.level; }); }
  function log(S, msg, type) {
    S.log.push({ d: S.day, t: Math.round(S.time), m: msg, k: type || 'info' });
    if (S.log.length > 160) S.log.shift();
  }
  /* ---------------- καιρός ---------------- */
  function weatherOf(S) {
    var id = (S && S.dayWeather) || 'clear';
    return WEATHER[id] || WEATHER.clear;
  }
  function weatherDelay(S) { return weatherOf(S).delay; }
  function rollWeather(S) {
    var r = rnd(S), acc = 0, id = 'clear';
    for (var i = 0; i < WEATHER_ODDS.length; i++) {
      acc += WEATHER_ODDS[i].w;
      if (r < acc) { id = WEATHER_ODDS[i].id; break; }
    }
    S.dayWeather = id;
    var w = WEATHER[id];
    log(S, w.icon + ' Καιρός ημέρας: ' + w.name + (w.delay ? ' — ' + w.desc : ''), w.delay ? 'warn' : 'info');
    return w;
  }

  function activeEvent(S, id) {
    for (var i = 0; i < S.events.length; i++) if (S.events[i].id === id) return S.events[i];
    return null;
  }

  /* ---------------- lookups ---------------- */
  function getVehicle(S, id) { for (var i = 0; i < S.fleet.length; i++) if (S.fleet[i].id === id) return S.fleet[i]; return null; }
  function getCourier(S, id) { for (var i = 0; i < S.staff.length; i++) if (S.staff[i].id === id) return S.staff[i]; return null; }
  function findOrder(S, id) { for (var i = 0; i < S.orders.length; i++) if (S.orders[i].id === id) return S.orders[i]; return null; }
  function removeOrder(S, id) {
    for (var i = 0; i < S.orders.length; i++) if (S.orders[i].id === id) { S.orders.splice(i, 1); return true; }
    return false;
  }
  function findTender(S, id) { for (var i = 0; i < S.tenders.length; i++) if (S.tenders[i].id === id) return S.tenders[i]; return null; }
  function findContract(S, id) { for (var i = 0; i < S.contracts.length; i++) if (S.contracts[i].id === id) return S.contracts[i]; return null; }

  /* ---------------- χωρητικότητα / ταχύτητα ---------------- */
  function capacityOf(S, v) {
    var base = VEHICLES[v.type].cap;
    if (has(S, 'sorting')) base += 2;
    base += (v.level || 0);
    return base;
  }
  function vehicleCanCarry(vtype, orderType) {
    var t = ORDER_TYPES[orderType];
    if (!t) return false;
    if (t.req === 'veh') return vtype !== 'bike';
    if (t.req === 'fast') return vtype === 'scooter' || vtype === 'drone';
    if (t.req === 'van') return vtype === 'van' || vtype === 'truck' || vtype === 'coldvan';
    if (t.req === 'cold') return vtype === 'coldvan';
    if (t.req === 'bulk') return vtype === 'van' || vtype === 'truck' || vtype === 'ferry';
    return true;
  }
  function courierLoad(S, c) {
    var w = 0;
    for (var i = 0; i < S.orders.length; i++) {
      var o = S.orders[i];
      if (o.assignedTo === c.id) w += o.weight;
    }
    return w;
  }
  function courierWorking(c) { return c.status === 'active'; }
  function vehicleSpeedMult(v) {
    var m = 1 + (v.level || 0) * 0.08;
    if (v.condition < 40) m *= 0.85;
    else if (v.condition < 70) m *= 0.95;
    return m;
  }
  function moraleMult(c) { return 0.75 + clamp(c.morale, 0, 100) / 200; }
  function hubLoadFactor(S) {
    var cap = 0, load = 0;
    for (var i = 0; i < S.hubs.length; i++) cap += hubCapacity(S, S.hubs[i]);
    for (var j = 0; j < S.orders.length; j++) load += S.orders[j].weight;
    if (cap <= 0) return 1.6;
    return clamp(1 + Math.max(0, load / cap - 0.7) * 0.8, 1, 1.8);
  }
  function hubCapacity(S, h) {
    var base = HUB_TYPES[h.type].cap;
    base *= (1 + (h.upgrades || 0) * 0.25);
    return Math.round(base);
  }
  function totalCapacity(S) {
    var cap = 0;
    for (var i = 0; i < S.fleet.length; i++) cap += capacityOf(S, S.fleet[i]);
    return cap;
  }
  function totalHubCapacity(S) {
    var cap = 0;
    for (var i = 0; i < S.hubs.length; i++) cap += hubCapacity(S, S.hubs[i]);
    return cap;
  }
  function campaignBoost(S, rid) {
    var m = S.marketing[rid];
    if (!m) return 0;
    if (m.until < S.day) return 0;
    return m.boost;
  }

  /* ---------------- μερίδιο αγοράς ---------------- */
  function playerWeight(S, rid) {
    var r = regionById(rid);
    var w = S.rep * r.price * (hasHub(S, rid) ? 1.35 : 0.55);
    w *= (1 + campaignBoost(S, rid));
    w *= (1 + (S.level - 1) * 0.02);
    return Math.max(1, w);
  }
  // RIVAL_SCALE: κρατά το συνολικό βάρος των 4 ανταγωνιστών σε επίπεδο όπου
  // ο παίκτης μπορεί ρεαλιστικά να φτάσει 55% (εξαγορά) και 60% (νίκη).
  var RIVAL_SCALE = 0.45;
  function rivalWeight(S, rv, rid) {
    var r = regionById(rid);
    var w = rv.rep * rv.price * (rv.home === rid ? 1.5 : 1.0) * rv.strength;
    w *= (1 + (rv.aggr - 1) * 0.15);
    return Math.max(1, w * RIVAL_SCALE);
  }
  function marketShare(S, rid) {
    var total = playerWeight(S, rid);
    for (var i = 0; i < S.rivals.length; i++) total += rivalWeight(S, S.rivals[i], rid);
    return playerWeight(S, rid) / total;
  }
  function avgShare(S) {
    var regs = unlockedRegions(S), sum = 0;
    for (var i = 0; i < regs.length; i++) sum += marketShare(S, regs[i].id);
    return regs.length ? sum / regs.length : 0;
  }
  function dominantRegions(S) {
    var regs = unlockedRegions(S), out = [];
    for (var i = 0; i < regs.length; i++) if (marketShare(S, regs[i].id) >= 0.6) out.push(regs[i].id);
    return out;
  }

  /* ---------------- factories ---------------- */
  function makeVehicle(S, type, leased) {
    var d = VEHICLES[type];
    return {
      id: uid(S), type: type, name: d.name, icon: d.icon,
      condition: 100, level: 0, leased: !!leased,
      busyUntil: 0, broken: false
    };
  }
  function makeCourier(S, vehicleId) {
    var speed = rndInt(S, 40, 70);
    var care = rndInt(S, 40, 70);
    var rel = rndInt(S, 45, 80);
    return {
      id: uid(S), name: pick(S, NAMES),
      speed: speed, care: care, reliability: rel,
      salary: Math.round(28 + speed * 0.35 + care * 0.2 + rel * 0.15),
      morale: 70, training: 0, vehicleId: vehicleId || null,
      status: 'active', nextFree: 0, hired: S.day
    };
  }
  function makeHub(S, region, type) {
    return { id: uid(S), region: region, type: type, condition: 100, upgrades: 0 };
  }
  function makeOrder(S, from, to, type, contractId) {
    var t = ORDER_TYPES[type] || ORDER_TYPES.standard;
    var w = rndInt(S, t.weight[0], t.weight[1]);
    var rf = regionById(from), rt = regionById(to);
    var base = 38 + w * 7;
    var reward = base * t.mult * ((rf.price + rt.price) / 2);
    reward *= (S.pricing[type] || 1);
    if (has(S, 'dynprice')) reward *= 1.08;
    if (has(S, 'loyalty')) reward *= 1.10;
    if (has(S, 'intl')) reward *= 1.20;
    var sla = t.sla;
    if (activeEvent(S, 'blackfriday')) sla = Math.round(sla * 0.8);
    return {
      id: uid(S), from: from, to: to, type: type,
      weight: w, reward: Math.round(reward), sla: sla,
      deadline: absOf(S) + sla, created: absOf(S),
      assignedTo: null, eta: 0, contractId: contractId || null,
      status: 'queued'
    };
  }
  function makeTender(S, client, regions, volume, days, type) {
    var budget = round2(rndF(S, 2.6, 4.6) * (regionById(regions[0]).price));
    var minSla = rndInt(S, 85, 95);
    var penalty = Math.round(volume * budget * 0.12);
    var minFleet = Math.max(1, Math.round(volume / 25));
    return {
      id: uid(S), client: client, regions: regions, volume: volume,
      days: days, type: type, budget: budget, minSla: minSla,
      penalty: penalty, minFleet: minFleet,
      expires: absOf(S) + rndInt(S, 240, 600),
      status: 'open', result: null
    };
  }

  /* ---------------- newGame ---------------- */
  function newGame(seed) {
    var S = {
      seed: seed || 1, rngState: (seed || 1) >>> 0,
      day: 1, time: 0, cash: 15000, rep: 50, xp: 0, level: 1,
      orders: [], fleet: [], staff: [], hubs: [], tenders: [], contracts: [],
      rivals: [], upgrades: {}, log: [], events: [], marketing: {},
      pricing: { standard: 1, express: 1, samehour: 1, fragile: 1, cold: 1, bulk: 1, cod: 1, ret: 1 },
      stats: { delivered: 0, late: 0, revenue: 0, cost: 0, tendersWon: 0, tendersLost: 0, penalties: 0, bids: 0 },
      loan: 0, loanRate: 0.02, gameOver: false, won: false, nextId: 1, dayDelivered: 0, dayRevenue: 0,
      history: [], weather: null, dayWeather: 'clear', ferryStrike: false, roadworks: null,
      lastDayReport: null, goal: null
    };
    S.hubs.push(makeHub(S, 'center', 'micro'));
    var v1 = makeVehicle(S, 'ebike', false);
    var v2 = makeVehicle(S, 'ebike', false);
    S.fleet.push(v1, v2);
    S.staff.push(makeCourier(S, v1.id));
    S.staff.push(makeCourier(S, v2.id));
    for (var i = 0; i < RIVAL_DEFS.length; i++) {
      var d = RIVAL_DEFS[i];
      S.rivals.push({ id: d.id, name: d.name, color: d.color, rep: d.rep, price: d.price, aggr: d.aggr, strength: d.strength, home: d.home });
    }
    S.goal = makeGoal(S);
    rollWeather(S);
    generateDayOrders(S);
    generateTenders(S);
    log(S, 'Καλώς ήρθες στην TENDA COURIER. Πρώτο hub στο Κέντρο.', 'good');
    return S;
  }

  function makeGoal(S) {
    return { share: 0.60, valuation: 250000, day: 60 };
  }

  /* ---------------- παραγγελίες ---------------- */
  function pickOrderType(S, rid) {
    var r = regionById(rid);
    var roll = rnd(S);
    if (r.id === 'hospital') {
      if (roll < 0.35) return 'cold';
      if (roll < 0.6) return 'samehour';
      if (roll < 0.8) return 'fragile';
      return 'express';
    }
    if (r.id === 'airport') {
      if (roll < 0.3) return 'express';
      if (roll < 0.5) return 'samehour';
      if (roll < 0.7) return 'cold';
      return 'standard';
    }
    if (r.id === 'industrial' || r.id === 'port') {
      if (roll < 0.4) return 'bulk';
      if (roll < 0.6) return 'standard';
      if (roll < 0.8) return 'cod';
      return 'ret';
    }
    if (r.id === 'islands') {
      if (roll < 0.4) return 'standard';
      if (roll < 0.6) return 'cold';
      if (roll < 0.8) return 'bulk';
      return 'express';
    }
    if (roll < 0.42) return 'standard';
    if (roll < 0.6) return 'express';
    if (roll < 0.72) return 'cod';
    if (roll < 0.82) return 'fragile';
    if (roll < 0.9) return 'ret';
    return 'samehour';
  }

  function generateDayOrders(S) {
    var regs = unlockedRegions(S);
    var base = 6 + S.level * 0.9;
    if (has(S, 'predict')) base *= 1.15;
    if (activeEvent(S, 'blackfriday')) base *= 2.5;
    if (activeEvent(S, 'storm')) base *= 1.2;
    var count = Math.round(base * (0.8 + rnd(S) * 0.5));
    for (var i = 0; i < count; i++) {
      var from = pick(S, regs).id;
      var to = pick(S, regs).id;
      if (to === from) to = pick(S, regs).id;
      var type = pickOrderType(S, from);
      S.orders.push(makeOrder(S, from, to, type, null));
    }
    // spot προσφορές
    var spots = rndInt(S, 1, 3);
    for (var k = 0; k < spots; k++) {
      var f2 = pick(S, regs).id, t2 = pick(S, regs).id;
      if (t2 === f2) t2 = pick(S, regs).id;
      var o = makeOrder(S, f2, t2, 'samehour', null);
      o.reward = Math.round(o.reward * 1.15);
      o.spot = true;
      S.orders.push(o);
    }
  }

  /* ---------------- tenders ---------------- */
  function generateTenders(S) {
    var regs = unlockedRegions(S);
    var n = 2 + Math.floor(S.level / 4);
    if (has(S, 'b2bteam')) n += 1;
    n = Math.min(n, 5);
    for (var i = 0; i < n; i++) {
      var c = pick(S, TENDER_CLIENTS);
      var vol = rndInt(S, c.vol[0], c.vol[1]);
      var days = rndInt(S, c.days[0], c.days[1]);
      var nRegs = rndInt(S, 1, Math.min(3, regs.length));
      var chosen = [];
      for (var j = 0; j < nRegs; j++) {
        var r = pick(S, regs).id;
        if (chosen.indexOf(r) < 0) chosen.push(r);
      }
      if (!chosen.length) chosen.push(regs[0].id);
      S.tenders.push(makeTender(S, c.name, chosen, vol, days, c.type));
    }
    if (activeEvent(S, 'publictender')) {
      var t = makeTender(S, 'Δημόσιος Διαγωνισμός', [regs[0].id], rndInt(S, 150, 300), 30, 'standard');
      t.budget = round2(t.budget * 1.25);
      t.penalty = Math.round(t.penalty * 1.5);
      t.public = true;
      S.tenders.push(t);
    }
  }

  function achievableSla(S, t) {
    var cap = totalCapacity(S);
    var fit = clamp(cap / Math.max(1, t.volume), 0, 1.5);
    var cov = 0;
    for (var i = 0; i < t.regions.length; i++) if (hasHub(S, t.regions[i])) cov++;
    cov = cov / Math.max(1, t.regions.length);
    var base = 58 + 24 * Math.min(1, fit) + 16 * cov + (S.rep - 50) * 0.22;
    if (has(S, 'routeai')) base += 3;
    if (has(S, 'autosort')) base += 2;
    return clamp(base, 35, 99);
  }

  function bidScore(S, t, bid, rep, fit) {
    var priceScore = clamp(t.budget / Math.max(0.5, bid.price), 0, 2) / 2;
    var slaScore = clamp(bid.sla / 100, 0, 1);
    var repScore = clamp(rep / 100, 0, 1);
    var extrasScore = clamp((bid.extras || []).length / 4, 0, 1);
    var risk = clamp((bid.sla - fit) / 100, 0, 1);
    var s = 0.34 * priceScore + 0.26 * slaScore + 0.20 * repScore + 0.10 * extrasScore - 0.30 * risk;
    if (has(S, 'b2bteam')) s += 0.03;
    return s;
  }

  function rivalBid(S, t, rv) {
    var price = t.budget * rv.price * rndF(S, 0.92, 1.10);
    var sla = clamp(rv.rep + 8 + rndF(S, 0, 10), 55, 99);
    var extras = [];
    if (rnd(S) < 0.45) extras.push('tracking');
    if (rnd(S) < 0.25) extras.push('insurance');
    return { price: round2(Math.max(0.5, price)), sla: Math.round(sla), extras: extras };
  }

  function submitBid(S, tenderId, bid) {
    var t = findTender(S, tenderId);
    if (!t || t.status !== 'open') return { ok: false, reason: 'Η προσφορά δεν είναι ανοιχτή' };
    if (S.gameOver) return { ok: false, reason: 'Το παιχνίδι έχει τελειώσει' };
    var price = Number(bid.price);
    var sla = Number(bid.sla);
    if (!isFinite(price) || price <= 0) return { ok: false, reason: 'Μη έγκυρη τιμή' };
    if (!isFinite(sla) || sla < 50 || sla > 100) return { ok: false, reason: 'SLA 50–100' };
    var extras = bid.extras || [];
    var fee = 50 + t.volume * 2;
    if (S.cash < fee) return { ok: false, reason: 'Δεν φτάνει το ταμείο για το bid fee' };

    S.cash -= fee;
    S.stats.cost += fee;
    S.stats.bids++;

    var fit = achievableSla(S, t);
    var myScore = bidScore(S, t, { price: price, sla: sla, extras: extras }, S.rep, fit);
    var best = { who: 'player', score: myScore, bid: { price: price, sla: sla, extras: extras } };

    for (var i = 0; i < S.rivals.length; i++) {
      var rv = S.rivals[i];
      var rb = rivalBid(S, t, rv);
      var rfit = clamp(60 + rv.strength * 20, 40, 99);
      var rs = bidScore(S, t, rb, rv.rep, rfit);
      if (rs > best.score) best = { who: rv.id, score: rs, bid: rb, rival: rv };
    }

    if (best.who === 'player') {
      t.status = 'won';
      t.result = { winner: 'player', score: round2(myScore), price: price, sla: sla };
      var c = {
        id: uid(S), client: t.client, regions: t.regions.slice(), volume: t.volume,
        type: t.type, price: price, sla: sla, extras: extras.slice(),
        penalty: t.penalty, minSla: t.minSla, daysLeft: t.days,
        totalDays: t.days, delivered: 0, late: 0, dayDelivered: 0, dayLate: 0,
        revenue: 0, penalties: 0, active: true
      };
      S.contracts.push(c);
      S.stats.tendersWon++;
      S.rep = clamp(S.rep + 1.5, 0, 100);
      log(S, '🏆 Κέρδισες το tender «' + t.client + '» (' + t.volume + ' δέματα/ημέρα, ' + t.days + ' ημέρες)', 'good');
      return { ok: true, won: true, contract: c, score: round2(myScore), fee: fee };
    }
    t.status = 'lost';
    t.result = { winner: best.who, score: round2(best.score), price: best.bid.price, sla: best.bid.sla };
    S.stats.tendersLost++;
    S.rep = clamp(S.rep - 0.4, 0, 100);
    log(S, '❌ Έχασες το tender «' + t.client + '» — το πήρε ' + (best.rival ? best.rival.name : 'αντίπαλος'), 'bad');
    return { ok: true, won: false, winner: best.who, score: round2(myScore), rivalScore: round2(best.score), fee: fee };
  }

  function skipTender(S, tenderId) {
    var t = findTender(S, tenderId);
    if (!t || t.status !== 'open') return false;
    t.status = 'skipped';
    return true;
  }

  /* ---------------- ανάθεση ---------------- */
  function trafficFactor(S, a, b) {
    var hour = START_HOUR + S.time / 60;
    var peak = 1;
    if (hour >= 9 && hour <= 11) peak = 1.25;
    else if (hour >= 16 && hour <= 18) peak = 1.30;
    else if (hour >= 12 && hour <= 14) peak = 1.10;
    var t = (a.traffic + b.traffic) / 2 * peak;
    if (S.roadworks && (S.roadworks.region === a.id || S.roadworks.region === b.id)) t *= 1.5;
    return t;
  }

  function travelMinutes(S, o, c, v) {
    var a = regionById(o.from), b = regionById(o.to);
    var d = dist(a, b);
    var base = d * 1.2;
    var speed = VEHICLES[v.type].speed * vehicleSpeedMult(v);
    if (c) speed *= moraleMult(c) * (1 + (c.speed - 50) / 250) * (1 + c.training * 0.06);
    var t = base / Math.max(0.35, speed);
    t *= trafficFactor(S, a, b);
    var pen = 1;
    if (!hasHub(S, o.from)) pen += 0.4;
    if (!hasHub(S, o.to)) pen += 0.2;
    t *= pen;
    t *= hubLoadFactor(S);
    if (has(S, 'routeai')) t *= 0.85;
    if (has(S, 'microful')) t *= 0.90;
    if (has(S, 'robot')) t *= 0.85;
    if (has(S, 'autosort')) t *= 0.95;
    if (activeEvent(S, 'storm')) t *= 1.4;
    t *= (1 + weatherDelay(S));
    if (a.ferry || b.ferry) t *= (S.ferryStrike ? 3.0 : 1.5);
    return Math.max(5, Math.round(t));
  }

  function assignOrder(S, orderId, courierId) {
    var o = findOrder(S, orderId);
    var c = getCourier(S, courierId);
    if (!o || !c) return { ok: false, reason: 'Δεν βρέθηκε' };
    if (o.assignedTo) return { ok: false, reason: 'Ήδη ανατεθειμένη' };
    if (c.status !== 'active') return { ok: false, reason: 'Ο διανομέας δεν είναι διαθέσιμος' };
    var v = c.vehicleId ? getVehicle(S, c.vehicleId) : null;
    if (!v) return { ok: false, reason: 'Χωρίς όχημα' };
    if (v.broken) return { ok: false, reason: 'Το όχημα είναι σε βλάβη' };
    if (!vehicleCanCarry(v.type, o.type)) return { ok: false, reason: 'Το όχημα δεν υποστηρίζει ' + ORDER_TYPES[o.type].name };
    if (VEHICLES[v.type].noRain && activeEvent(S, 'storm')) return { ok: false, reason: 'Drone καθηλωμένο (κακοκαιρία)' };
    if (VEHICLES[v.type].ferryOnly && !(regionById(o.from).ferry || regionById(o.to).ferry)) return { ok: false, reason: 'Ferry shuttle μόνο για νησιά' };
    if (VEHICLES[v.type].centerOnly && o.from !== 'center' && o.to !== 'center') return { ok: false, reason: 'Ποδήλατο μόνο στο Κέντρο' };
    if (courierLoad(S, c) + o.weight > capacityOf(S, v)) return { ok: false, reason: 'Υπέρβαση χωρητικότητας' };

    var start = Math.max(absOf(S), c.nextFree || 0);
    var mins = travelMinutes(S, o, c, v);
    o.assignedTo = c.id;
    o.eta = start + mins;
    o.status = 'transit';
    c.nextFree = o.eta;
    v.condition = clamp(v.condition - 0.6 - o.weight * 0.15, 0, 100);
    return { ok: true, eta: o.eta, minutes: mins };
  }

  function unassignOrder(S, orderId) {
    var o = findOrder(S, orderId);
    if (!o || !o.assignedTo) return false;
    var c = getCourier(S, o.assignedTo);
    o.assignedTo = null;
    o.eta = 0;
    o.status = 'queued';
    if (c) c.nextFree = absOf(S);
    return true;
  }

  function assignCandidates(S, orderId) {
    var o = findOrder(S, orderId);
    if (!o) return [];
    var out = [];
    for (var i = 0; i < S.staff.length; i++) {
      var c = S.staff[i];
      if (c.status !== 'active' || !c.vehicleId) continue;
      var v = getVehicle(S, c.vehicleId);
      if (!v || v.broken) continue;
      if (!vehicleCanCarry(v.type, o.type)) continue;
      if (courierLoad(S, c) + o.weight > capacityOf(S, v)) continue;
      out.push({ courier: c, vehicle: v, minutes: travelMinutes(S, o, c, v) });
    }
    out.sort(function (a, b) { return a.minutes - b.minutes; });
    return out;
  }

  function autoAssign(S) {
    var assigned = 0;
    var queue = S.orders.filter(function (o) { return !o.assignedTo; });
    queue.sort(function (a, b) { return a.deadline - b.deadline; });
    for (var i = 0; i < queue.length; i++) {
      var cands = assignCandidates(S, queue[i].id);
      if (cands.length) {
        var r = assignOrder(S, queue[i].id, cands[0].courier.id);
        if (r.ok) assigned++;
      }
    }
    return assigned;
  }

  /* ---------------- tick / παράδοση ---------------- */
  function completeDelivery(S, o) {
    var onTime = absOf(S) <= o.deadline;
    var reward = Math.round(o.reward * (onTime ? 1 : 0.7));
    S.cash += reward;
    S.stats.revenue += reward;
    S.stats.delivered++;
    S.dayDelivered = (S.dayDelivered || 0) + 1;
    S.dayRevenue = (S.dayRevenue || 0) + reward;
    if (!onTime) S.stats.late++;
    S.rep = clamp(S.rep + (onTime ? 0.12 : -0.55), 0, 100);
    S.xp += onTime ? 4 : 1;

    if (o.contractId) {
      var c = findContract(S, o.contractId);
      if (c) {
        c.delivered++;
        c.dayDelivered++;
        c.revenue += reward;
        if (!onTime) { c.late++; c.dayLate++; }
      }
    }
    if (!onTime) log(S, '⏰ Καθυστέρηση: ' + regionById(o.from).name + ' → ' + regionById(o.to).name, 'bad');
    removeOrder(S, o.id);
    return { onTime: onTime, reward: reward };
  }

  function tick(S, minutes) {
    if (S.gameOver) return { ended: false };
    var step = Math.max(1, Math.round(minutes));
    var left = step;
    var guard = 0;
    while (left > 0 && guard++ < 200) {
      var toEnd = DAY_MIN - S.time;
      var use = Math.min(left, toEnd);
      S.time += use;
      left -= use;
      processDeliveries(S);
      if (S.time >= DAY_MIN) {
        endDay(S);
        if (S.gameOver) return { ended: true };
      }
    }
    return { ended: false };
  }

  function processDeliveries(S) {
    var now = absOf(S);
    var done = [];
    for (var i = 0; i < S.orders.length; i++) {
      var o = S.orders[i];
      if (o.assignedTo && o.eta > 0 && now >= o.eta) done.push(o);
    }
    for (var j = 0; j < done.length; j++) completeDelivery(S, done[j]);
    // ληγμένες χωρίς ανάθεση
    for (var k = S.orders.length - 1; k >= 0; k--) {
      var q = S.orders[k];
      if (!q.assignedTo && now > q.deadline) {
        S.rep = clamp(S.rep - 0.8, 0, 100);
        S.stats.late++;
        if (q.contractId) {
          var c = findContract(S, q.contractId);
          if (c) { c.late++; c.dayLate++; c.delivered++; c.dayDelivered++; }
        }
        log(S, '💀 Χάθηκε παραγγελία (SLA): ' + regionById(q.from).name + ' → ' + regionById(q.to).name, 'bad');
        S.orders.splice(k, 1);
      }
    }
  }

  /* ---------------- rivals AI ---------------- */
  function rivalTurn(S) {
    for (var i = 0; i < S.rivals.length; i++) {
      var rv = S.rivals[i];
      var share = marketShare(S, rv.home);
      if (share < 0.18) {
        rv.aggr = clamp(rv.aggr + 0.03, 0.4, 1.8);
        rv.price = clamp(rv.price - 0.02, 0.6, 1.5);
        if (chance(S, 0.25)) log(S, '📉 Η ' + rv.name + ' έριξε τις τιμές (αντεπίθεση)', 'warn');
      } else if (share > 0.45) {
        rv.price = clamp(rv.price + 0.01, 0.6, 1.5);
      }
      rv.rep = clamp(rv.rep + (chance(S, 0.5) ? 0.3 : -0.2), 20, 95);
    }
  }

  function acquireCost(S, rivalId) {
    var rv = null;
    for (var i = 0; i < S.rivals.length; i++) if (S.rivals[i].id === rivalId) rv = S.rivals[i];
    if (!rv) return Infinity;
    return Math.round(60000 * rv.strength * (1 + rv.rep / 100));
  }
  function canAcquire(S, rivalId) {
    var rv = null;
    for (var i = 0; i < S.rivals.length; i++) if (S.rivals[i].id === rivalId) rv = S.rivals[i];
    if (!rv) return { ok: false, reason: 'Άγνωστος αντίπαλος' };
    if (marketShare(S, rv.home) < 0.55) return { ok: false, reason: 'Χρειάζεσαι ≥55% μερίδιο στο ' + regionById(rv.home).name };
    var cost = acquireCost(S, rivalId);
    if (S.cash < cost) return { ok: false, reason: 'Χρειάζεσαι ' + cost + ' cash' };
    return { ok: true, cost: cost };
  }
  function acquireRival(S, rivalId) {
    var chk = canAcquire(S, rivalId);
    if (!chk.ok) return chk;
    var idx = -1;
    for (var i = 0; i < S.rivals.length; i++) if (S.rivals[i].id === rivalId) idx = i;
    var rv = S.rivals[idx];
    S.cash -= chk.cost;
    S.stats.cost += chk.cost;
    S.rep = clamp(S.rep + 4, 0, 100);
    S.xp += 120;
    // παίρνεις στόλο + προσωπικό
    var v = makeVehicle(S, 'van', false);
    S.fleet.push(v);
    S.staff.push(makeCourier(S, v.id));
    if (!hasHub(S, rv.home)) S.hubs.push(makeHub(S, rv.home, 'micro'));
    S.rivals.splice(idx, 1);
    log(S, '🤝 Εξαγόρασες την ' + rv.name + '! Πήρες στόλο, πελάτες και hub στο ' + regionById(rv.home).name, 'good');
    return { ok: true, cost: chk.cost };
  }

  /* ---------------- αγορές ---------------- */
  function buyVehicle(S, type, leased) {
    var d = VEHICLES[type];
    if (!d) return { ok: false, reason: 'Άγνωστο όχημα' };
    if (d.unlock > S.level) return { ok: false, reason: 'Ξεκλειδώνει στο επίπεδο ' + d.unlock };
    if (type === 'drone' && !has(S, 'dronelane')) return { ok: false, reason: 'Χρειάζεται Drone Corridor' };
    var cost = leased ? Math.round(d.price * 0.25) : d.price;
    if (S.cash < cost) return { ok: false, reason: 'Δεν φτάνει το ταμείο' };
    S.cash -= cost;
    S.stats.cost += cost;
    var v = makeVehicle(S, type, leased);
    S.fleet.push(v);
    log(S, (leased ? '📄 Leasing: ' : '🚚 Αγορά: ') + d.name, 'info');
    return { ok: true, vehicle: v, cost: cost };
  }

  function sellVehicle(S, vehicleId) {
    var v = getVehicle(S, vehicleId);
    if (!v) return { ok: false, reason: 'Δεν βρέθηκε' };
    for (var i = 0; i < S.staff.length; i++) if (S.staff[i].vehicleId === vehicleId) S.staff[i].vehicleId = null;
    var price = Math.round(VEHICLES[v.type].price * 0.55 * (v.condition / 100));
    S.cash += price;
    S.fleet.splice(S.fleet.indexOf(v), 1);
    log(S, '💸 Πώληση ' + v.name + ' για ' + price, 'info');
    return { ok: true, price: price };
  }

  /* χρειάζεται service; (φθορά ή βλάβη) */
  function needsService(v) {
    if (!v) return false;
    return v.broken === true || v.condition < 60;
  }

  function serviceVehicle(S, vehicleId) {
    var v = getVehicle(S, vehicleId);
    if (!v) return { ok: false, reason: 'Δεν βρέθηκε' };
    var cost = Math.round(VEHICLES[v.type].price * 0.06 * (1 - v.condition / 100) + 40);
    if (S.cash < cost) return { ok: false, reason: 'Δεν φτάνει το ταμείο' };
    S.cash -= cost;
    S.stats.cost += cost;
    v.condition = 100;
    v.broken = false;
    return { ok: true, cost: cost };
  }

  function upgradeVehicle(S, vehicleId) {
    var v = getVehicle(S, vehicleId);
    if (!v) return { ok: false, reason: 'Δεν βρέθηκε' };
    if (v.level >= 3) return { ok: false, reason: 'Μέγιστο επίπεδο' };
    var cost = Math.round(VEHICLES[v.type].price * 0.18 * (v.level + 1));
    if (S.cash < cost) return { ok: false, reason: 'Δεν φτάνει το ταμείο' };
    S.cash -= cost;
    S.stats.cost += cost;
    v.level++;
    return { ok: true, cost: cost, level: v.level };
  }

  function hireCourier(S, vehicleId) {
    var cost = 300;
    if (S.cash < cost) return { ok: false, reason: 'Δεν φτάνει το ταμείο' };
    S.cash -= cost;
    S.stats.cost += cost;
    var c = makeCourier(S, vehicleId || null);
    S.staff.push(c);
    log(S, '👤 Προσλήφθηκε ο/η ' + c.name, 'info');
    return { ok: true, courier: c, cost: cost };
  }

  function fireCourier(S, courierId) {
    var c = getCourier(S, courierId);
    if (!c) return { ok: false, reason: 'Δεν βρέθηκε' };
    var sev = Math.round(c.salary * 3);
    S.cash -= sev;
    S.stats.cost += sev;
    S.rep = clamp(S.rep - 0.5, 0, 100);
    for (var i = 0; i < S.orders.length; i++) if (S.orders[i].assignedTo === courierId) unassignOrder(S, S.orders[i].id);
    S.staff.splice(S.staff.indexOf(c), 1);
    return { ok: true, cost: sev };
  }

  function trainCourier(S, courierId) {
    var c = getCourier(S, courierId);
    if (!c) return { ok: false, reason: 'Δεν βρέθηκε' };
    if (c.training >= 3) return { ok: false, reason: 'Μέγιστη εκπαίδευση' };
    var cost = 400 * (c.training + 1);
    if (S.cash < cost) return { ok: false, reason: 'Δεν φτάνει το ταμείο' };
    S.cash -= cost;
    S.stats.cost += cost;
    c.training++;
    c.speed = clamp(c.speed + 6, 0, 100);
    c.care = clamp(c.care + 5, 0, 100);
    c.salary = Math.round(c.salary * 1.12);
    return { ok: true, cost: cost, training: c.training };
  }

  function raiseCourier(S, courierId) {
    var c = getCourier(S, courierId);
    if (!c) return { ok: false, reason: 'Δεν βρέθηκε' };
    var cost = Math.round(c.salary * 2);
    if (S.cash < cost) return { ok: false, reason: 'Δεν φτάνει το ταμείο' };
    S.cash -= cost;
    c.salary = Math.round(c.salary * 1.15);
    c.morale = clamp(c.morale + 20, 0, 100);
    return { ok: true, cost: cost };
  }

  function assignVehicleToCourier(S, courierId, vehicleId) {
    var c = getCourier(S, courierId);
    if (!c) return { ok: false, reason: 'Δεν βρέθηκε διανομέας' };
    if (vehicleId) {
      var v = getVehicle(S, vehicleId);
      if (!v) return { ok: false, reason: 'Δεν βρέθηκε όχημα' };
      for (var i = 0; i < S.staff.length; i++) {
        if (S.staff[i].id !== courierId && S.staff[i].vehicleId === vehicleId) S.staff[i].vehicleId = null;
      }
    }
    c.vehicleId = vehicleId || null;
    return { ok: true };
  }

  function buildHub(S, regionId, type) {
    var d = HUB_TYPES[type];
    if (!d) return { ok: false, reason: 'Άγνωστος τύπος' };
    if (d.unlock > S.level) return { ok: false, reason: 'Ξεκλειδώνει στο επίπεδο ' + d.unlock };
    if (hasHub(S, regionId)) return { ok: false, reason: 'Υπάρχει ήδη hub εκεί' };
    var r = regionById(regionId);
    if (r.unlock > S.level) return { ok: false, reason: 'Η περιοχή είναι κλειδωμένη' };
    if (d.ferryOnly && !r.ferry) return { ok: false, reason: 'Island depot μόνο σε νησιά' };
    if (S.cash < d.cost) return { ok: false, reason: 'Δεν φτάνει το ταμείο' };
    S.cash -= d.cost;
    S.stats.cost += d.cost;
    var h = makeHub(S, regionId, type);
    S.hubs.push(h);
    log(S, '🏢 Νέο ' + d.name + ' στο ' + r.name, 'good');
    return { ok: true, hub: h, cost: d.cost };
  }

  function upgradeHub(S, regionId) {
    var h = hubOf(S, regionId);
    if (!h) return { ok: false, reason: 'Δεν υπάρχει hub' };
    if (h.upgrades >= 3) return { ok: false, reason: 'Μέγιστες αναβαθμίσεις' };
    var cost = Math.round(HUB_TYPES[h.type].cost * 0.35 * (h.upgrades + 1));
    if (S.cash < cost) return { ok: false, reason: 'Δεν φτάνει το ταμείο' };
    S.cash -= cost;
    S.stats.cost += cost;
    h.upgrades++;
    return { ok: true, cost: cost, upgrades: h.upgrades };
  }

  function buyUpgrade(S, id) {
    var u = null;
    for (var i = 0; i < UPGRADES.length; i++) if (UPGRADES[i].id === id) u = UPGRADES[i];
    if (!u) return { ok: false, reason: 'Άγνωστη αναβάθμιση' };
    if (has(S, id)) return { ok: false, reason: 'Ήδη ενεργή' };
    if (S.upgrades[id] && S.upgrades[id].status === 'building') return { ok: false, reason: 'Σε κατασκευή' };
    if (u.req && !has(S, u.req)) return { ok: false, reason: 'Απαιτείται: ' + u.req };
    if (S.cash < u.cost) return { ok: false, reason: 'Δεν φτάνει το ταμείο' };
    S.cash -= u.cost;
    S.stats.cost += u.cost;
    S.upgrades[id] = { status: 'building', left: u.days };
    log(S, '⚙️ Ξεκίνησε: ' + u.name + ' (' + u.days + ' ημέρες)', 'info');
    return { ok: true, days: u.days };
  }

  function setPricing(S, type, mult) {
    if (!ORDER_TYPES[type]) return { ok: false, reason: 'Άγνωστος τύπος' };
    S.pricing[type] = clamp(Number(mult) || 1, 0.7, 1.5);
    return { ok: true, value: S.pricing[type] };
  }

  function runCampaign(S, regionId) {
    var cost = 1200;
    if (S.cash < cost) return { ok: false, reason: 'Δεν φτάνει το ταμείο' };
    S.cash -= cost;
    S.stats.cost += cost;
    S.marketing[regionId] = { until: S.day + 5, boost: 0.35 };
    log(S, '📣 Campaign στο ' + regionById(regionId).name + ' (5 ημέρες)', 'info');
    return { ok: true, cost: cost };
  }

  function takeLoan(S, amount) {
    amount = Math.round(amount);
    if (amount <= 0) return { ok: false, reason: 'Μη έγκυρο ποσό' };
    var maxLoan = 20000 + S.level * 8000;
    if (S.loan + amount > maxLoan) return { ok: false, reason: 'Μέγιστο δάνειο ' + maxLoan };
    S.loan += amount;
    S.cash += amount;
    S.loanRate = clamp(0.015 + S.loan / 400000, 0.015, 0.06);
    log(S, '🏦 Δάνειο ' + amount + ' (επιτόκιο ' + (S.loanRate * 100).toFixed(1) + '%/ημέρα)', 'warn');
    return { ok: true, amount: amount };
  }

  function repayLoan(S, amount) {
    amount = Math.round(Math.min(amount, S.loan, S.cash));
    if (amount <= 0) return { ok: false, reason: 'Μη έγκυρο ποσό' };
    S.loan -= amount;
    S.cash -= amount;
    return { ok: true, amount: amount };
  }

  /* ---------------- events ---------------- */
  function rollEvents(S) {
    if (!chance(S, 0.22)) return;
    var def = pick(S, EVENT_DEFS);
    if (activeEvent(S, def.id)) return;
    var ev = { id: def.id, name: def.name, desc: def.desc, until: S.day + def.days };
    if (def.id === 'roadworks') {
      var regs = unlockedRegions(S);
      ev.region = pick(S, regs).id;
      S.roadworks = { region: ev.region, until: ev.until };
    }
    if (def.id === 'storm') S.weather = 'storm';
    if (def.id === 'ferrystrike') S.ferryStrike = true;
    if (def.id === 'viral') {
      if (chance(S, 0.55)) { S.rep = clamp(S.rep + 10, 0, 100); ev.desc = '+10 φήμη'; }
      else { S.rep = clamp(S.rep - 15, 0, 100); ev.desc = '−15 φήμη'; }
    }
    if (def.id === 'audit') {
      var fine = 500 + S.level * 200;
      S.cash -= fine;
      S.stats.cost += fine;
      ev.desc = 'Πρόστιμο ' + fine;
    }
    if (def.id === 'poach') {
      var best = null;
      for (var i = 0; i < S.staff.length; i++) if (!best || S.staff[i].speed > best.speed) best = S.staff[i];
      if (best && chance(S, 0.5)) {
        var raise = Math.round(best.salary * 2);
        if (S.cash >= raise) {
          S.cash -= raise;
          best.salary = Math.round(best.salary * 1.2);
          best.morale = clamp(best.morale + 15, 0, 100);
          ev.desc = 'Κράτησες τον ' + best.name + ' με αύξηση ' + raise;
        } else {
          S.staff.splice(S.staff.indexOf(best), 1);
          ev.desc = 'Έχασες τον ' + best.name;
        }
      } else {
        ev.desc = 'Κανείς δεν δέχτηκε την προσφορά';
      }
    }
    if (def.id === 'publictender') ev.desc = 'Νέος δημόσιος διαγωνισμός αύριο';
    S.events.push(ev);
    log(S, '📰 ' + ev.name + ': ' + ev.desc, 'warn');
  }

  function expireEvents(S) {
    var keep = [];
    for (var i = 0; i < S.events.length; i++) {
      if (S.events[i].until >= S.day) keep.push(S.events[i]);
    }
    S.events = keep;
    if (!activeEvent(S, 'storm')) S.weather = null;
    if (!activeEvent(S, 'ferrystrike')) S.ferryStrike = false;
    if (S.roadworks && S.roadworks.until < S.day) S.roadworks = null;
  }

  /* ---------------- endDay ---------------- */
  function endDay(S) {
    var rep = { day: S.day, revenue: 0, expenses: 0, delivered: 0, salaries: 0, upkeep: 0, rent: 0, fuel: 0, interest: 0, penalties: 0, passive: 0, net: 0, notes: [] };
    // έσοδα/παραδόσεις της ημέρας που κλείνει (πριν μηδενιστούν)
    rep.revenue = S.dayRevenue || 0;
    rep.delivered = S.dayDelivered || 0;

    // 1. συμβόλαια: ημερήσια παραγωγή παραγγελιών
    for (var ci = 0; ci < S.contracts.length; ci++) {
      var c = S.contracts[ci];
      if (!c.active) continue;
      var n = Math.max(1, Math.round(c.volume / 4));
      for (var k = 0; k < n; k++) {
        var from = pick(S, c.regions);
        var to = pick(S, c.regions);
        if (to === from) to = pick(S, c.regions);
        var o = makeOrder(S, from, to, c.type, c.id);
        o.reward = Math.round(c.price * o.weight * 1.0);
        S.orders.push(o);
      }
    }

    // 2. μισθοί
    for (var si = 0; si < S.staff.length; si++) {
      var st = S.staff[si];
      rep.salaries += st.salary;
      st.morale = clamp(st.morale - (st.morale < 40 ? 3 : 1), 0, 100);
      if (st.morale < 25 && chance(S, 0.12)) {
        log(S, '😞 Ο/Η ' + st.name + ' παραιτήθηκε (χαμηλό ηθικό)', 'bad');
        for (var oi = 0; oi < S.orders.length; oi++) if (S.orders[oi].assignedTo === st.id) unassignOrder(S, S.orders[oi].id);
        S.staff.splice(si, 1); si--;
      }
    }

    // 3. upkeep + φθορά
    for (var vi = 0; vi < S.fleet.length; vi++) {
      var v = S.fleet[vi];
      rep.upkeep += VEHICLES[v.type].upkeep * (v.leased ? 1.6 : 1);
      v.condition = clamp(v.condition - 1.2, 0, 100);
      if (v.condition < 15 && !v.broken && chance(S, 0.35)) {
        v.broken = true;
        log(S, '🔧 Βλάβη: ' + v.name + ' εκτός υπηρεσίας', 'bad');
        rep.notes.push({ k: 'bad', m: '🔧 Βλάβη: ' + v.name + ' εκτός υπηρεσίας — χρειάζεται service' });
      }
    }

    // 4. ενοίκια hubs
    for (var hi = 0; hi < S.hubs.length; hi++) rep.rent += HUB_TYPES[S.hubs[hi].type].rent;

    // 5. καύσιμα
    var fuelBase = S.fleet.length * 12;
    if (activeEvent(S, 'fuel')) fuelBase *= 2;
    rep.fuel = Math.round(fuelBase);

    // 6. τόκοι
    rep.interest = Math.round(S.loan * S.loanRate);

    // 7. ρήτρες συμβολαίων
    for (var cj = 0; cj < S.contracts.length; cj++) {
      var ct = S.contracts[cj];
      if (!ct.active) continue;
      var tot = ct.dayDelivered;
      var onTime = tot > 0 ? (tot - ct.dayLate) / tot : 1;
      if (tot > 0 && onTime * 100 < ct.minSla) {
        rep.penalties += ct.penalty;
        ct.penalties += ct.penalty;
        S.rep = clamp(S.rep - 2.5, 0, 100);
        log(S, '⚠️ Ρήτρα ' + ct.penalty + ' — «' + ct.client + '» on-time ' + Math.round(onTime * 100) + '% < ' + ct.minSla + '%', 'bad');
      }
      ct.dayDelivered = 0;
      ct.dayLate = 0;
      ct.daysLeft--;
      if (ct.daysLeft <= 0) {
        ct.active = false;
        S.rep = clamp(S.rep + 3, 0, 100);
        S.xp += 40;
        log(S, '✅ Ολοκληρώθηκε το συμβόλαιο «' + ct.client + '»', 'good');
      }
    }
    S.contracts = S.contracts.filter(function (x) { return x.active; });

    // 8. παθητικό εισόδημα
    if (has(S, 'franchise')) rep.passive = 250;

    // 9. φήμη από upgrades
    if (has(S, 'tracking')) S.rep = clamp(S.rep + 0.15, 0, 100);
    if (has(S, 'portal')) S.rep = clamp(S.rep + 0.10, 0, 100);

    // 10. κατασκευές
    for (var uid2 in S.upgrades) {
      if (!Object.prototype.hasOwnProperty.call(S.upgrades, uid2)) continue;
      var u = S.upgrades[uid2];
      if (u.status === 'building') {
        u.left--;
        if (u.left <= 0) {
          u.status = 'done';
          var nm = uid2;
          for (var ui = 0; ui < UPGRADES.length; ui++) if (UPGRADES[ui].id === uid2) nm = UPGRADES[ui].name;
          log(S, '✅ Ολοκληρώθηκε: ' + nm, 'good');
        }
      }
    }

    // 11. σύνολα
    var totalCost = rep.salaries + rep.upkeep + rep.rent + rep.fuel + rep.interest + rep.penalties;
    S.cash += rep.passive - totalCost;
    S.stats.cost += totalCost;
    rep.expenses = totalCost;
    rep.net = rep.passive - totalCost;
    S.lastDayReport = rep;

    // 12. rivals + events
    rivalTurn(S);
    expireEvents(S);
    rollEvents(S);

    // 13. νέα ημέρα
    S.day++;
    S.time = 0;
    S.dayDelivered = 0;
    S.dayRevenue = 0;
    for (var fi = 0; fi < S.fleet.length; fi++) S.fleet[fi].busyUntil = 0;
    for (var gi = 0; gi < S.staff.length; gi++) S.staff[gi].nextFree = 0;
    S.tenders = S.tenders.filter(function (t) { return t.status === 'open'; });
    rollWeather(S);
    generateDayOrders(S);
    generateTenders(S);

    // 14. level
    checkLevel(S);

    // 15. ήττα / νίκη
    if (S.cash < 0) {
      S.negDays = (S.negDays || 0) + 1;
      if (S.negDays >= 3) { S.gameOver = true; S.loseReason = 'Πτώχευση'; }
    } else S.negDays = 0;
    if (S.rep < 15) {
      S.badRepDays = (S.badRepDays || 0) + 1;
      if (S.badRepDays >= 10) { S.gameOver = true; S.loseReason = 'Κακή φήμη'; }
    } else S.badRepDays = 0;

    var dom = dominantRegions(S);
    if (dom.length >= unlockedRegions(S).length && S.cash >= S.goal.valuation) {
      S.won = true;
      S.gameOver = true;
    }

    S.history.push({ day: S.day - 1, cash: Math.round(S.cash), rep: Math.round(S.rep), share: round2(avgShare(S)) });
    if (S.history.length > 90) S.history.shift();
    return rep;
  }

  function checkLevel(S) {
    var lv = 1;
    for (var i = 0; i < LEVEL_XP.length; i++) if (S.xp >= LEVEL_XP[i]) lv = i + 1;
    if (lv > S.level) {
      S.level = lv;
      log(S, '⭐ Νέο επίπεδο: ' + lv, 'good');
      var regs = REGIONS.filter(function (r) { return r.unlock === lv; });
      for (var j = 0; j < regs.length; j++) log(S, '🔓 Ξεκλείδωσε: ' + regs[j].name, 'good');
    }
  }

  function onTimePct(S) {
    var t = S.stats.delivered;
    if (!t) return 100;
    return Math.round(((t - S.stats.late) / t) * 1000) / 10;
  }

  function valuation(S) {
    var v = S.cash + S.fleet.length * 6000 + S.hubs.length * 12000 + S.contracts.length * 8000;
    v += S.rep * 400 + avgShare(S) * 60000;
    v -= S.loan;
    return Math.round(v);
  }

  function finalScore(S) {
    return Math.round(
      Math.max(0, S.cash) * 0.4 +
      S.stats.revenue * 0.2 +
      onTimePct(S) * 120 +
      S.rep * 60 +
      S.fleet.length * 300 +
      S.hubs.length * 800 +
      S.stats.tendersWon * 500 -
      S.stats.penalties * 2
    );
  }

  function alerts(S) {
    var out = [];
    var now = absOf(S);
    // οι βλάβες μπαίνουν πρώτες: είναι άμεση απώλεια δυναμικότητας και δεν
    // πρέπει να κόβονται από το όριο των 6 ειδοποιήσεων
    for (var b = 0; b < S.fleet.length; b++) {
      if (S.fleet[b].broken) out.push({ k: 'broken', m: '🔧 Βλάβη: ' + S.fleet[b].name + ' — χρειάζεται service' });
    }
    for (var i = 0; i < S.orders.length; i++) {
      var o = S.orders[i];
      if (!o.assignedTo && o.deadline - now < 120) {
        out.push({ k: 'sla', m: 'SLA σε κίνδυνο: ' + regionById(o.from).name + ' → ' + regionById(o.to).name });
      }
    }
    for (var j = 0; j < S.tenders.length; j++) {
      var t = S.tenders[j];
      if (t.status === 'open' && t.expires - now < 120) out.push({ k: 'tender', m: 'Λήγει προσφορά: ' + t.client });
    }
    if (S.cash < 0) out.push({ k: 'cash', m: 'Αρνητικό ταμείο!' });
    if (S.rep < 40) out.push({ k: 'rep', m: 'Χαμηλή φήμη' });
    return out.slice(0, 6);
  }

  /* ---------------- save / load ---------------- */
  function serialize(S) { return JSON.stringify(S); }
  function deserialize(str) {
    var S = JSON.parse(str);
    if (!S || typeof S !== 'object') throw new Error('bad save');
    if (!S.pricing) S.pricing = { standard: 1, express: 1, samehour: 1, fragile: 1, cold: 1, bulk: 1, cod: 1, ret: 1 };
    if (!S.stats) S.stats = { delivered: 0, late: 0, revenue: 0, cost: 0, tendersWon: 0, tendersLost: 0, penalties: 0, bids: 0 };
    if (!S.marketing) S.marketing = {};
    if (!S.events) S.events = [];
    if (!S.history) S.history = [];
    if (!S.nextId) S.nextId = 1000;
    if (!S.goal) S.goal = makeGoal(S);
    if (!S.dayWeather || !WEATHER[S.dayWeather]) S.dayWeather = 'clear';
    if (typeof S.dayDelivered !== 'number') S.dayDelivered = 0;
    if (typeof S.dayRevenue !== 'number') S.dayRevenue = 0;
    return S;
  }

  return {
    DAY_MIN: DAY_MIN, START_HOUR: START_HOUR, SAVE_KEY: SAVE_KEY,
    REGIONS: REGIONS, HUB_TYPES: HUB_TYPES, VEHICLES: VEHICLES,
    ORDER_TYPES: ORDER_TYPES, EXTRAS: EXTRAS, UPGRADES: UPGRADES,
    RIVAL_DEFS: RIVAL_DEFS, EVENT_DEFS: EVENT_DEFS, LEVEL_XP: LEVEL_XP,
    WEATHER: WEATHER, WEATHER_ODDS: WEATHER_ODDS,
    weatherOf: weatherOf, weatherDelay: weatherDelay, rollWeather: rollWeather,
    RIVAL_SCALE: RIVAL_SCALE,
    clamp: clamp, round2: round2, rnd: rnd, rndInt: rndInt, rndF: rndF,
    pick: pick, chance: chance, regionById: regionById, dist: dist,
    absOf: absOf, has: has, hasHub: hasHub, hubOf: hubOf,
    unlockedRegions: unlockedRegions, log: log, activeEvent: activeEvent,
    getVehicle: getVehicle, getCourier: getCourier, findOrder: findOrder,
    findTender: findTender, findContract: findContract,
    capacityOf: capacityOf, vehicleCanCarry: vehicleCanCarry,
    courierLoad: courierLoad, vehicleSpeedMult: vehicleSpeedMult,
    moraleMult: moraleMult, hubCapacity: hubCapacity, totalCapacity: totalCapacity,
    totalHubCapacity: totalHubCapacity, hubLoadFactor: hubLoadFactor,
    campaignBoost: campaignBoost, playerWeight: playerWeight, rivalWeight: rivalWeight,
    marketShare: marketShare, avgShare: avgShare, dominantRegions: dominantRegions,
    makeVehicle: makeVehicle, makeCourier: makeCourier, makeHub: makeHub,
    makeOrder: makeOrder, makeTender: makeTender, newGame: newGame, makeGoal: makeGoal,
    pickOrderType: pickOrderType, generateDayOrders: generateDayOrders,
    generateTenders: generateTenders, achievableSla: achievableSla,
    bidScore: bidScore, rivalBid: rivalBid, submitBid: submitBid, skipTender: skipTender,
    trafficFactor: trafficFactor, travelMinutes: travelMinutes,
    assignOrder: assignOrder, unassignOrder: unassignOrder,
    assignCandidates: assignCandidates, autoAssign: autoAssign,
    completeDelivery: completeDelivery, tick: tick, processDeliveries: processDeliveries,
    rivalTurn: rivalTurn, acquireCost: acquireCost, canAcquire: canAcquire, acquireRival: acquireRival,
    buyVehicle: buyVehicle, sellVehicle: sellVehicle, serviceVehicle: serviceVehicle,
    needsService: needsService,
    upgradeVehicle: upgradeVehicle, hireCourier: hireCourier, fireCourier: fireCourier,
    trainCourier: trainCourier, raiseCourier: raiseCourier,
    assignVehicleToCourier: assignVehicleToCourier,
    buildHub: buildHub, upgradeHub: upgradeHub, buyUpgrade: buyUpgrade,
    setPricing: setPricing, runCampaign: runCampaign,
    takeLoan: takeLoan, repayLoan: repayLoan,
    rollEvents: rollEvents, expireEvents: expireEvents, endDay: endDay,
    checkLevel: checkLevel, onTimePct: onTimePct, valuation: valuation,
    finalScore: finalScore, alerts: alerts,
    serialize: serialize, deserialize: deserialize
  };
})();
if (typeof module !== 'undefined' && module.exports) module.exports = TendaCore;
/*CORE_END*/

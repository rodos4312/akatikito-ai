/* TENDA COURIER — engine tests (node _tenda_test.js) */
'use strict';
var C = require('./core.js');

var pass = 0, fail = 0, fails = [];
function ok(cond, name, extra) {
  if (cond) { pass++; }
  else { fail++; fails.push(name + (extra ? ' :: ' + extra : '')); }
}
function near(a, b, tol, name) {
  ok(Math.abs(a - b) <= tol, name, 'expected ~' + b + ' got ' + a);
}
function noNaN(obj, path) {
  path = path || 'S';
  if (typeof obj === 'number') { ok(isFinite(obj), 'NaN/Inf at ' + path, String(obj)); return; }
  if (!obj || typeof obj !== 'object') return;
  if (Array.isArray(obj)) { obj.forEach(function (v, i) { noNaN(v, path + '[' + i + ']'); }); return; }
  Object.keys(obj).forEach(function (k) { noNaN(obj[k], path + '.' + k); });
}

/* ---------- 1. newGame ---------- */
(function () {
  var S = C.newGame(42);
  ok(S.day === 1, 'newGame: day 1');
  ok(S.cash === 15000, 'newGame: cash 15000', String(S.cash));
  ok(S.rep === 50, 'newGame: rep 50');
  ok(S.level === 1, 'newGame: level 1');
  ok(S.hubs.length === 1 && S.hubs[0].region === 'center', 'newGame: 1 hub στο Κέντρο');
  ok(S.fleet.length === 2, 'newGame: 2 οχήματα');
  ok(S.staff.length === 2, 'newGame: 2 διανομείς');
  ok(S.rivals.length === 4, 'newGame: 4 αντίπαλοι');
  ok(S.orders.length > 0, 'newGame: παραγγελίες υπάρχουν');
  ok(S.tenders.length >= 2, 'newGame: tenders υπάρχουν');
  ok(S.staff[0].vehicleId === S.fleet[0].id, 'newGame: διανομέας δεμένος με όχημα');
  noNaN(S);
})();

/* ---------- 2. deterministic RNG ---------- */
(function () {
  var a = C.newGame(7), b = C.newGame(7);
  ok(a.orders.length === b.orders.length, 'RNG: ίδιο seed → ίδιες παραγγελίες');
  ok(a.orders[0].reward === b.orders[0].reward, 'RNG: ίδιο reward');
  var c = C.newGame(8);
  ok(a.orders[0].reward !== c.orders[0].reward || a.orders.length !== c.orders.length, 'RNG: διαφορετικό seed → διαφορετικό');
})();

/* ---------- 3. χωρητικότητα / όχημα-τύπος ---------- */
(function () {
  var S = C.newGame(1);
  var ebike = S.fleet[0];
  ok(C.capacityOf(S, ebike) === 3, 'capacity: ebike 3', String(C.capacityOf(S, ebike)));
  ok(C.vehicleCanCarry('ebike', 'standard') === true, 'carry: ebike standard');
  ok(C.vehicleCanCarry('ebike', 'cold') === false, 'carry: ebike όχι cold');
  ok(C.vehicleCanCarry('coldvan', 'cold') === true, 'carry: coldvan cold');
  ok(C.vehicleCanCarry('scooter', 'samehour') === true, 'carry: scooter samehour');
  ok(C.vehicleCanCarry('van', 'samehour') === false, 'carry: van όχι samehour');
  ok(C.vehicleCanCarry('truck', 'bulk') === true, 'carry: truck bulk');
  ok(C.vehicleCanCarry('bike', 'express') === false, 'carry: bike όχι express');
  S.upgrades.sorting = { status: 'done' };
  ok(C.capacityOf(S, ebike) === 5, 'capacity: +2 με sorting', String(C.capacityOf(S, ebike)));
})();

/* ---------- 4. ανάθεση παραγγελίας ---------- */
(function () {
  var S = C.newGame(3);
  var o = C.makeOrder(S, 'center', 'suburbs', 'standard', null);
  S.orders.push(o);
  var c = S.staff[0];
  var r = C.assignOrder(S, o.id, c.id);
  ok(r.ok === true, 'assign: επιτυχία', r.reason);
  ok(o.assignedTo === c.id, 'assign: assignedTo');
  ok(o.eta > C.absOf(S), 'assign: eta στο μέλλον');
  ok(o.status === 'transit', 'assign: status transit');
  var r2 = C.assignOrder(S, o.id, S.staff[1].id);
  ok(r2.ok === false, 'assign: δεν ανατίθεται δύο φορές');
  ok(C.unassignOrder(S, o.id) === true, 'unassign: ok');
  ok(o.assignedTo === null, 'unassign: καθαρίστηκε');
})();

/* ---------- 5. υπέρβαση χωρητικότητας ---------- */
(function () {
  var S = C.newGame(5);
  var c = S.staff[0];
  var v = C.getVehicle(S, c.vehicleId);
  var cap = C.capacityOf(S, v);
  var made = 0;
  for (var i = 0; i < 40 && made < cap + 2; i++) {
    var o = C.makeOrder(S, 'center', 'suburbs', 'standard', null);
    o.weight = 1;
    S.orders.push(o);
    var r = C.assignOrder(S, o.id, c.id);
    if (r.ok) made++;
  }
  ok(made === cap, 'capacity: γεμίζει ακριβώς μέχρι cap', 'made=' + made + ' cap=' + cap);
  var extra = C.makeOrder(S, 'center', 'suburbs', 'standard', null);
  extra.weight = 1;
  S.orders.push(extra);
  var r3 = C.assignOrder(S, extra.id, c.id);
  ok(r3.ok === false, 'capacity: μπλοκάρει πάνω από cap');
})();

/* ---------- 6. tick / παράδοση / SLA ---------- */
(function () {
  var S = C.newGame(11);
  var o = C.makeOrder(S, 'center', 'suburbs', 'standard', null);
  S.orders.push(o);
  var c = S.staff[0];
  C.assignOrder(S, o.id, c.id);
  var before = S.cash;
  var guard = 0;
  while (S.orders.indexOf(o) >= 0 && guard++ < 200) C.tick(S, 10);
  ok(S.orders.indexOf(o) < 0, 'tick: παραγγελία ολοκληρώθηκε');
  ok(S.cash > before, 'tick: έσοδο μπήκε', before + ' -> ' + S.cash);
  ok(S.stats.delivered >= 1, 'tick: delivered counter');
})();

/* ---------- 7. καθυστέρηση → μειωμένη αμοιβή ---------- */
(function () {
  var S = C.newGame(13);
  S.time = 10;                       // ώστε absOf > 0
  var o = C.makeOrder(S, 'center', 'suburbs', 'standard', null);
  o.deadline = C.absOf(S) - 5;       // ήδη ληγμένη
  o.assignedTo = S.staff[0].id;
  o.eta = C.absOf(S);                // έτοιμη για παράδοση τώρα
  S.orders.push(o);
  var reward = o.reward;
  var cashBefore = S.cash;
  var repBefore = S.rep;
  C.processDeliveries(S);
  ok(S.cash - cashBefore === Math.round(reward * 0.7), 'late: αμοιβή ×0.7', String(S.cash - cashBefore));
  ok(S.rep < repBefore, 'late: φήμη έπεσε');
  ok(S.stats.late >= 1, 'late: counter');
})();

/* ---------- 8. tenders: bid κερδίζει ---------- */
(function () {
  var S = C.newGame(17);
  var t = S.tenders[0];
  var cashBefore = S.cash;
  var r = C.submitBid(S, t.id, { price: 0.6, sla: 100, extras: ['tracking', 'insurance'] });
  ok(r.ok === true, 'bid: εκτελέστηκε', r.reason);
  ok(S.cash < cashBefore, 'bid: πληρώθηκε fee');
  ok(r.won === true, 'bid: κέρδισε με επιθετική προσφορά', 'score=' + r.score);
  ok(S.contracts.length === 1, 'bid: δημιουργήθηκε συμβόλαιο');
  ok(S.stats.tendersWon === 1, 'bid: tendersWon');
  ok(t.status === 'won', 'bid: tender status won');
})();

/* ---------- 9. tenders: bid χάνει ---------- */
(function () {
  var S = C.newGame(19);
  var t = S.tenders[0];
  var r = C.submitBid(S, t.id, { price: t.budget * 1.5, sla: 60, extras: [] });
  ok(r.ok === true, 'bid lose: εκτελέστηκε');
  ok(r.won === false, 'bid lose: έχασε με ακριβή/χαμηλό SLA', 'score=' + r.score);
  ok(S.stats.tendersLost === 1, 'bid lose: counter');
  ok(S.contracts.length === 0, 'bid lose: κανένα συμβόλαιο');
})();

/* ---------- 10. bid validation ---------- */
(function () {
  var S = C.newGame(23);
  var t = S.tenders[0];
  ok(C.submitBid(S, t.id, { price: -5, sla: 90 }).ok === false, 'bid: αρνητική τιμή απορρίπτεται');
  ok(C.submitBid(S, t.id, { price: 3, sla: 20 }).ok === false, 'bid: SLA <50 απορρίπτεται');
  ok(C.submitBid(S, t.id, { price: 3, sla: 120 }).ok === false, 'bid: SLA >100 απορρίπτεται');
  ok(C.submitBid(S, 99999, { price: 3, sla: 90 }).ok === false, 'bid: άγνωστο tender');
  S.cash = 10;
  ok(C.submitBid(S, t.id, { price: 3, sla: 90 }).ok === false, 'bid: χωρίς cash απορρίπτεται');
})();

/* ---------- 11. achievableSla ---------- */
(function () {
  var S = C.newGame(29);
  var t = S.tenders[0];
  var a = C.achievableSla(S, t);
  ok(a >= 35 && a <= 99, 'sla: εντός ορίων', String(a));
  var v = C.makeVehicle(S, 'truck', false);
  S.fleet.push(v);
  var b = C.achievableSla(S, t);
  ok(b >= a, 'sla: περισσότερη χωρητικότητα → όχι χειρότερο', a + ' -> ' + b);
})();

/* ---------- 12. endDay οικονομικά ---------- */
(function () {
  var S = C.newGame(31);
  var cashBefore = S.cash;
  var rep = C.endDay(S);
  ok(rep.salaries > 0, 'endDay: μισθοί > 0');
  ok(rep.upkeep > 0, 'endDay: upkeep > 0');
  ok(rep.rent > 0, 'endDay: ενοίκιο > 0');
  ok(rep.fuel > 0, 'endDay: καύσιμα > 0');
  var expected = rep.passive - (rep.salaries + rep.upkeep + rep.rent + rep.fuel + rep.interest + rep.penalties);
  ok(rep.net === expected, 'endDay: net = passive - costs', rep.net + ' vs ' + expected);
  near(S.cash, cashBefore + rep.net, 0.01, 'endDay: cash ενημερώθηκε σωστά');
  ok(S.day === 2, 'endDay: day++');
  ok(S.time === 0, 'endDay: time reset');
})();

/* ---------- 13. ρήτρα συμβολαίου ---------- */
(function () {
  var S = C.newGame(37);
  var t = S.tenders[0];
  C.submitBid(S, t.id, { price: 0.6, sla: 100, extras: [] });
  var c = S.contracts[0];
  ok(!!c, 'ρήτρα: συμβόλαιο υπάρχει');
  c.dayDelivered = 10;
  c.dayLate = 5; // 50% on-time < minSla
  var cashBefore = S.cash;
  var rep = C.endDay(S);
  ok(rep.penalties === c.penalty, 'ρήτρα: χρεώθηκε', rep.penalties + ' vs ' + c.penalty);
  ok(S.cash < cashBefore, 'ρήτρα: cash έπεσε');
})();

/* ---------- 14. συμβόλαιο ολοκληρώνεται ---------- */
(function () {
  var S = C.newGame(41);
  var t = S.tenders[0];
  C.submitBid(S, t.id, { price: 0.6, sla: 100, extras: [] });
  var c = S.contracts[0];
  c.daysLeft = 1;
  c.dayDelivered = 4;
  c.dayLate = 0;
  C.endDay(S);
  ok(S.contracts.length === 0, 'contract: ολοκληρώθηκε και αφαιρέθηκε');
})();

/* ---------- 15. αγορές / όρια ---------- */
(function () {
  var S = C.newGame(43);
  ok(C.buyVehicle(S, 'truck', false).ok === false, 'buy: truck κλειδωμένο σε lv1');
  ok(C.buyVehicle(S, 'drone', false).ok === false, 'buy: drone χωρίς corridor');
  var r = C.buyVehicle(S, 'ebike', false);
  ok(r.ok === true, 'buy: ebike ok');
  ok(S.fleet.length === 3, 'buy: fleet +1');
  S.cash = 0;
  ok(C.buyVehicle(S, 'ebike', false).ok === false, 'buy: χωρίς cash');
})();

/* ---------- 16. leasing ---------- */
(function () {
  var S = C.newGame(47);
  var r = C.buyVehicle(S, 'ebike', true);
  ok(r.ok === true, 'lease: ok');
  ok(r.vehicle.leased === true, 'lease: flag');
  ok(r.cost === Math.round(1200 * 0.25), 'lease: 25% του κόστους', String(r.cost));
})();

/* ---------- 17. service / upgrade όχημα ---------- */
(function () {
  var S = C.newGame(53);
  var v = S.fleet[0];
  v.condition = 20;
  var r = C.serviceVehicle(S, v.id);
  ok(r.ok === true, 'service: ok');
  ok(v.condition === 100, 'service: condition 100');
  var u = C.upgradeVehicle(S, v.id);
  ok(u.ok === true, 'upgrade: ok');
  ok(v.level === 1, 'upgrade: level 1');
  v.level = 3;
  ok(C.upgradeVehicle(S, v.id).ok === false, 'upgrade: max 3');
})();

/* ---------- 18. προσωπικό ---------- */
(function () {
  var S = C.newGame(59);
  var n = S.staff.length;
  var r = C.hireCourier(S, null);
  ok(r.ok === true, 'hire: ok');
  ok(S.staff.length === n + 1, 'hire: +1');
  var c = r.courier;
  var t = C.trainCourier(S, c.id);
  ok(t.ok === true, 'train: ok');
  ok(c.training === 1, 'train: level 1');
  c.training = 3;
  ok(C.trainCourier(S, c.id).ok === false, 'train: max 3');
  var m = c.morale;
  C.raiseCourier(S, c.id);
  ok(c.morale > m, 'raise: morale +');
  var f = C.fireCourier(S, c.id);
  ok(f.ok === true, 'fire: ok');
  ok(S.staff.length === n, 'fire: -1');
})();

/* ---------- 19. assignVehicleToCourier ---------- */
(function () {
  var S = C.newGame(61);
  var v = C.makeVehicle(S, 'van', false);
  S.fleet.push(v);
  var c = S.staff[0];
  var r = C.assignVehicleToCourier(S, c.id, v.id);
  ok(r.ok === true, 'assignVeh: ok');
  ok(c.vehicleId === v.id, 'assignVeh: δεμένο');
  var other = S.staff[1];
  C.assignVehicleToCourier(S, other.id, v.id);
  ok(c.vehicleId === null, 'assignVeh: αφαιρέθηκε από τον προηγούμενο');
  ok(other.vehicleId === v.id, 'assignVeh: νέος κάτοχος');
})();

/* ---------- 20. hubs ---------- */
(function () {
  var S = C.newGame(67);
  ok(C.buildHub(S, 'center', 'micro').ok === false, 'hub: διπλό απορρίπτεται');
  ok(C.buildHub(S, 'airport', 'micro').ok === false, 'hub: κλειδωμένη περιοχή');
  var r = C.buildHub(S, 'suburbs', 'micro');
  ok(r.ok === true, 'hub: suburbs ok');
  ok(S.hubs.length === 2, 'hub: +1');
  var u = C.upgradeHub(S, 'suburbs');
  ok(u.ok === true, 'hub upgrade: ok');
  ok(S.hubs[1].upgrades === 1, 'hub upgrade: level 1');
  var capBefore = C.hubCapacity(S, S.hubs[1]);
  S.hubs[1].upgrades = 3;
  ok(C.hubCapacity(S, S.hubs[1]) > capBefore, 'hub upgrade: +capacity');
  ok(C.upgradeHub(S, 'suburbs').ok === false, 'hub upgrade: max 3');
})();

/* ---------- 21. upgrades ---------- */
(function () {
  var S = C.newGame(71);
  ok(C.buyUpgrade(S, 'autosort').ok === false, 'upgrade: απαιτεί sorting');
  var r = C.buyUpgrade(S, 'sorting');
  ok(r.ok === true, 'upgrade: sorting ok');
  ok(S.upgrades.sorting.status === 'building', 'upgrade: building');
  ok(C.buyUpgrade(S, 'sorting').ok === false, 'upgrade: δεν αγοράζεται 2η φορά');
  S.upgrades.sorting.left = 1;
  C.endDay(S);
  ok(S.upgrades.sorting.status === 'done', 'upgrade: ολοκληρώθηκε μετά από ημέρες');
  ok(C.has(S, 'sorting') === true, 'upgrade: has() true');
})();

/* ---------- 22. pricing ---------- */
(function () {
  var S = C.newGame(73);
  ok(C.setPricing(S, 'standard', 1.5).ok === true, 'pricing: ok');
  ok(S.pricing.standard === 1.5, 'pricing: value');
  C.setPricing(S, 'standard', 9);
  ok(S.pricing.standard === 1.5, 'pricing: clamp 1.5');
  C.setPricing(S, 'standard', 0.1);
  ok(S.pricing.standard === 0.7, 'pricing: clamp 0.7');
  ok(C.setPricing(S, 'nope', 1).ok === false, 'pricing: άγνωστος τύπος');
})();

/* ---------- 23. δάνεια ---------- */
(function () {
  var S = C.newGame(79);
  var r = C.takeLoan(S, 5000);
  ok(r.ok === true, 'loan: ok');
  ok(S.loan === 5000, 'loan: ποσό');
  ok(S.cash === 20000, 'loan: cash +');
  ok(C.takeLoan(S, 999999).ok === false, 'loan: όριο');
  var p = C.repayLoan(S, 2000);
  ok(p.ok === true, 'repay: ok');
  ok(S.loan === 3000, 'repay: υπόλοιπο');
})();

/* ---------- 24. campaign / market share ---------- */
(function () {
  var S = C.newGame(83);
  var s1 = C.marketShare(S, 'center');
  ok(s1 > 0 && s1 < 1, 'share: εντός 0..1', String(s1));
  C.runCampaign(S, 'center');
  var s2 = C.marketShare(S, 'center');
  ok(s2 > s1, 'share: campaign αυξάνει μερίδιο', s1 + ' -> ' + s2);
  var avg = C.avgShare(S);
  ok(avg > 0 && avg < 1, 'share: avg εντός 0..1');
})();

/* ---------- 25. rivals / εξαγορά ---------- */
(function () {
  var S = C.newGame(89);
  var rv = S.rivals[0];
  ok(C.canAcquire(S, rv.id).ok === false, 'acquire: όχι με χαμηλό μερίδιο');
  S.rep = 100;
  S.cash = 500000;
  var chk = C.canAcquire(S, rv.id);
  ok(chk.ok === true, 'acquire: ok με 100 rep + cash', chk.reason);
  var n = S.rivals.length;
  var a = C.acquireRival(S, rv.id);
  ok(a.ok === true, 'acquire: εκτελέστηκε');
  ok(S.rivals.length === n - 1, 'acquire: αντίπαλος αφαιρέθηκε');
})();

/* ---------- 26. events ---------- */
(function () {
  var S = C.newGame(97);
  S.events.push({ id: 'storm', name: 'Κακοκαιρία', desc: '', until: S.day + 2 });
  ok(C.activeEvent(S, 'storm') !== null, 'event: ενεργό');
  var o = C.makeOrder(S, 'center', 'suburbs', 'standard', null);
  var c = S.staff[0];
  var v = C.getVehicle(S, c.vehicleId);
  var t1 = C.travelMinutes(S, o, c, v);
  S.events = [];
  var t2 = C.travelMinutes(S, o, c, v);
  ok(t1 > t2, 'event: κακοκαιρία αυξάνει χρόνο', t1 + ' vs ' + t2);
  S.events.push({ id: 'storm', name: '', desc: '', until: S.day - 1 });
  C.expireEvents(S);
  ok(C.activeEvent(S, 'storm') === null, 'event: έληξε');
})();

/* ---------- 27. ferry strike ---------- */
(function () {
  var S = C.newGame(101);
  S.level = 12;
  var o = C.makeOrder(S, 'port', 'islands', 'standard', null);
  var c = S.staff[0];
  var v = C.getVehicle(S, c.vehicleId);
  var t1 = C.travelMinutes(S, o, c, v);
  S.ferryStrike = true;
  var t2 = C.travelMinutes(S, o, c, v);
  ok(t2 > t1, 'ferry: απεργία αυξάνει χρόνο', t1 + ' vs ' + t2);
})();

/* ---------- 28. save / load ---------- */
(function () {
  var S = C.newGame(103);
  C.tick(S, 200);
  var str = C.serialize(S);
  var S2 = C.deserialize(str);
  ok(S2.day === S.day, 'save: day');
  ok(S2.cash === S.cash, 'save: cash');
  ok(S2.orders.length === S.orders.length, 'save: orders');
  ok(S2.fleet.length === S.fleet.length, 'save: fleet');
  ok(S2.staff.length === S.staff.length, 'save: staff');
  ok(S2.rngState === S.rngState, 'save: rng state');
  var S3 = C.deserialize(JSON.stringify({ day: 5 }));
  ok(S3.pricing.standard === 1, 'save: migration pricing');
  ok(S3.stats.delivered === 0, 'save: migration stats');
})();

/* ---------- 29. level up ---------- */
(function () {
  var S = C.newGame(107);
  S.xp = 100000;
  C.checkLevel(S);
  ok(S.level === C.LEVEL_XP.length, 'level: max', String(S.level));
  S.xp = 0; S.level = 1;
  S.xp = C.LEVEL_XP[2];
  C.checkLevel(S);
  ok(S.level === 3, 'level: 3 από xp');
})();

/* ---------- 30. game over / win ---------- */
(function () {
  var S = C.newGame(109);
  S.cash = -100;
  C.endDay(S); C.endDay(S); C.endDay(S);
  ok(S.gameOver === true, 'lose: πτώχευση μετά 3 ημέρες');
  ok(S.loseReason === 'Πτώχευση', 'lose: λόγος');

  var W = C.newGame(113);
  W.level = 15;
  W.rep = 100;
  W.cash = 400000;
  W.rivals = [];
  var dom = C.dominantRegions(W);
  ok(dom.length === C.unlockedRegions(W).length, 'win: κυριαρχεί παντού', dom.length + '/' + C.unlockedRegions(W).length);
  C.endDay(W);
  ok(W.won === true, 'win: won flag');
})();

/* ---------- 31. onTimePct / valuation / score ---------- */
(function () {
  var S = C.newGame(127);
  ok(C.onTimePct(S) === 100, 'onTime: 100 χωρίς παραδόσεις');
  S.stats.delivered = 10; S.stats.late = 2;
  ok(C.onTimePct(S) === 80, 'onTime: 80%', String(C.onTimePct(S)));
  ok(C.valuation(S) > 0, 'valuation: > 0');
  ok(C.finalScore(S) >= 0, 'score: >= 0');
})();

/* ---------- 32. alerts ---------- */
(function () {
  var S = C.newGame(131);
  S.cash = -50;
  S.rep = 30;
  var a = C.alerts(S);
  ok(a.length > 0, 'alerts: υπάρχουν');
  ok(a.length <= 6, 'alerts: max 6');
  var hasCash = a.some(function (x) { return x.k === 'cash'; });
  ok(hasCash, 'alerts: cash alert');
})();

/* ---------- 32b. alerts: όχημα σε βλάβη ---------- */
(function () {
  var S = C.newGame(133);
  S.fleet[0].broken = true;
  var a = C.alerts(S);
  var hasBroken = a.some(function (x) { return x.k === 'broken'; });
  ok(hasBroken, 'alerts: ειδοποίηση βλάβης οχήματος');
  var msg = a.filter(function (x) { return x.k === 'broken'; })[0];
  ok(msg && msg.m.indexOf(S.fleet[0].name) >= 0, 'alerts: το μήνυμα βλάβης αναφέρει το όχημα', msg && msg.m);
  S.fleet[0].broken = false;
  var a2 = C.alerts(S);
  ok(!a2.some(function (x) { return x.k === 'broken'; }), 'alerts: χωρίς ειδοποίηση όταν το όχημα επισκευαστεί');
})();

/* ---------- 32c. endDay: η βλάβη καταγράφεται στο report ---------- */
(function () {
  var S = C.newGame(139);
  S.fleet[0].condition = 0;
  var found = false;
  for (var d = 0; d < 40 && !found; d++) {
    var rep = C.endDay(S);
    if (rep.notes && rep.notes.length) found = true;
    if (S.gameOver) break;
  }
  ok(found, 'endDay: η βλάβη οχήματος μπαίνει στο report.notes');
})();

/* ---------- 33. autoAssign ---------- */
(function () {
  var S = C.newGame(137);
  var n = C.autoAssign(S);
  ok(n > 0, 'autoAssign: ανέθεσε', String(n));
  var assigned = S.orders.filter(function (o) { return o.assignedTo; }).length;
  ok(assigned === n, 'autoAssign: counter συμφωνεί');
})();

/* ---------- 34. 30ήμερο smoke: καμία εξαίρεση, κανένα NaN ---------- */
(function () {
  var S = C.newGame(149);
  for (var d = 0; d < 30; d++) {
    C.autoAssign(S);
    var guard = 0;
    while (S.time < C.DAY_MIN && guard++ < 200) C.tick(S, 30);
    if (S.gameOver) break;
  }
  ok(S.day >= 2, '30d: προχώρησε', 'day=' + S.day);
  noNaN(S);
  ok(isFinite(S.cash), '30d: cash finite');
  ok(S.rep >= 0 && S.rep <= 100, '30d: rep εντός ορίων', String(S.rep));
})();

/* ---------- 35. tick δεν χάνει ημέρες ---------- */
(function () {
  var S = C.newGame(151);
  C.tick(S, C.DAY_MIN);
  ok(S.day === 2, 'tick: 1 ημέρα → day 2', String(S.day));
  ok(S.time === 0, 'tick: time 0');
  C.tick(S, C.DAY_MIN * 2);
  ok(S.day === 4, 'tick: 2 ημέρες → day 4', String(S.day));
})();

/* ---------- 36. travelMinutes λογική ---------- */
(function () {
  var S = C.newGame(157);
  var c = S.staff[0];
  var v = C.getVehicle(S, c.vehicleId);
  var near1 = C.makeOrder(S, 'center', 'suburbs', 'standard', null);
  var far1 = C.makeOrder(S, 'center', 'airport', 'standard', null);
  var tNear = C.travelMinutes(S, near1, c, v);
  var tFar = C.travelMinutes(S, far1, c, v);
  ok(tFar > tNear, 'travel: μακρινότερη περιοχή = περισσότερος χρόνος', tNear + ' vs ' + tFar);
  ok(tNear >= 5, 'travel: min 5 λεπτά');
  var fast = C.makeVehicle(S, 'drone', false);
  var tFast = C.travelMinutes(S, near1, c, fast);
  ok(tFast < tNear, 'travel: drone γρηγορότερο', tFast + ' vs ' + tNear);
})();

/* ---------- 37. hub load factor ---------- */
(function () {
  var S = C.newGame(163);
  var f1 = C.hubLoadFactor(S);
  for (var i = 0; i < 200; i++) {
    var o = C.makeOrder(S, 'center', 'suburbs', 'bulk', null);
    S.orders.push(o);
  }
  var f2 = C.hubLoadFactor(S);
  ok(f2 > f1, 'hubLoad: υπερφόρτωση αυξάνει παράγοντα', f1 + ' -> ' + f2);
  ok(f2 <= 1.8, 'hubLoad: max 1.8');
})();

/* ---------- 38. skipTender ---------- */
(function () {
  var S = C.newGame(167);
  var t = S.tenders[0];
  ok(C.skipTender(S, t.id) === true, 'skip: ok');
  ok(t.status === 'skipped', 'skip: status');
  ok(C.submitBid(S, t.id, { price: 3, sla: 90 }).ok === false, 'skip: δεν δέχεται bid μετά');
})();

/* ---------- 39. sellVehicle ---------- */
(function () {
  var S = C.newGame(173);
  var v = S.fleet[0];
  var n = S.fleet.length;
  var r = C.sellVehicle(S, v.id);
  ok(r.ok === true, 'sell: ok');
  ok(S.fleet.length === n - 1, 'sell: -1');
  ok(S.staff[0].vehicleId === null, 'sell: διανομέας ξεδέθηκε');
})();

/* ---------- 40. processDeliveries ληγμένη χωρίς ανάθεση ---------- */
(function () {
  var S = C.newGame(179);
  S.time = 10;
  var o = C.makeOrder(S, 'center', 'suburbs', 'standard', null);
  o.deadline = C.absOf(S) - 1;
  S.orders.push(o);
  var repBefore = S.rep;
  C.processDeliveries(S);
  ok(S.orders.indexOf(o) < 0, 'expired: αφαιρέθηκε');
  ok(S.rep < repBefore, 'expired: φήμη έπεσε');
})();

/* ---------- 41. καιρός ημέρας ---------- */
(function () {
  var S = C.newGame(211);
  ok(typeof S.dayWeather === 'string', 'weather: υπάρχει καιρός ημέρας', String(S.dayWeather));
  ok(['clear', 'rain', 'snow'].indexOf(S.dayWeather) >= 0, 'weather: γνωστό id', S.dayWeather);
  ok(C.weatherOf(S).icon.length > 0, 'weather: εικονίδιο υπάρχει');
  ok(C.weatherDelay(S) === C.WEATHER[S.dayWeather].delay, 'weather: delay ταιριάζει με τον τύπο');

  var a = C.newGame(311), b = C.newGame(311);
  ok(a.dayWeather === b.dayWeather, 'weather: ίδιο seed → ίδιος καιρός', a.dayWeather + ' vs ' + b.dayWeather);

  // όλοι οι τύποι εμφανίζονται σε 200 ημέρες
  var seen = {};
  var S2 = C.newGame(401);
  for (var i = 0; i < 200; i++) { C.rollWeather(S2); seen[S2.dayWeather] = 1; }
  ok(seen.clear && seen.rain && seen.snow, 'weather: και οι 3 τύποι εμφανίζονται', JSON.stringify(seen));
})();

/* ---------- 42. βροχή +20% / χιόνι +40% χρόνος παράδοσης ---------- */
(function () {
  var S = C.newGame(223);
  var o = C.makeOrder(S, 'center', 'suburbs', 'standard', null);
  var c = S.staff[0];
  var v = C.getVehicle(S, c.vehicleId);
  S.dayWeather = 'clear';
  var tClear = C.travelMinutes(S, o, c, v);
  S.dayWeather = 'rain';
  var tRain = C.travelMinutes(S, o, c, v);
  S.dayWeather = 'snow';
  var tSnow = C.travelMinutes(S, o, c, v);
  ok(tRain > tClear, 'weather: βροχή πιο αργή από καθαρό', tClear + ' -> ' + tRain);
  ok(tSnow > tRain, 'weather: χιόνι πιο αργό από βροχή', tRain + ' -> ' + tSnow);
  near(tRain / tClear, 1.20, 0.06, 'weather: βροχή ≈ +20%');
  near(tSnow / tClear, 1.40, 0.07, 'weather: χιόνι ≈ +40%');

  // το ETA της ανάθεσης επηρεάζεται
  S.dayWeather = 'clear';
  var o2 = C.makeOrder(S, 'center', 'suburbs', 'standard', null);
  S.orders.push(o2);
  var r1 = C.assignOrder(S, o2.id, c.id);
  ok(r1.ok === true, 'weather: ανάθεση ok');
  var minsClear = r1.minutes;
  C.unassignOrder(S, o2.id);
  S.dayWeather = 'snow';
  var r2 = C.assignOrder(S, o2.id, c.id);
  ok(r2.ok === true && r2.minutes > minsClear, 'weather: χιόνι αυξάνει το ETA', minsClear + ' -> ' + (r2 && r2.minutes));
})();

/* ---------- 43. νέος καιρός κάθε ημέρα + save/load ---------- */
(function () {
  var S = C.newGame(229);
  var first = S.dayWeather;
  var changed = false;
  for (var i = 0; i < 12; i++) {
    C.endDay(S);
    if (S.dayWeather !== first) changed = true;
    ok(['clear', 'rain', 'snow'].indexOf(S.dayWeather) >= 0, 'weather: έγκυρος καιρός μετά την ημέρα ' + S.day + ' (d' + i + ')', S.dayWeather);
  }
  ok(changed, 'weather: ο καιρός αλλάζει ανά ημέρα');

  var S2 = C.deserialize(C.serialize(S));
  ok(S2.dayWeather === S.dayWeather, 'weather: διατηρείται στο save/load', S2.dayWeather);
  var old = C.deserialize(JSON.stringify({ day: 3, cash: 100 }));
  ok(old.dayWeather === 'clear', 'weather: παλιό save → clear', String(old.dayWeather));
})();

/* ---------- 44. μετρητής παραδόσεων ημέρας ---------- */
(function () {
  var S = C.newGame(233);
  ok(S.dayDelivered === 0, 'dayDelivered: ξεκινά 0', String(S.dayDelivered));
  var o = C.makeOrder(S, 'center', 'suburbs', 'standard', null);
  S.orders.push(o);
  var c = S.staff[0];
  var r = C.assignOrder(S, o.id, c.id);
  ok(r.ok === true, 'dayDelivered: ανάθεση ok');
  S.time = 30;                       // το processDeliveries απαιτεί eta > 0
  o.eta = C.absOf(S);
  C.processDeliveries(S);
  ok(S.dayDelivered === 1, 'dayDelivered: +1 μετά από παράδοση', String(S.dayDelivered));
  ok(S.stats.delivered === 1, 'dayDelivered: το συνολικό counter μένει σωστό', String(S.stats.delivered));

  C.endDay(S);
  ok(S.dayDelivered === 0, 'dayDelivered: μηδενίζεται στη νέα ημέρα', String(S.dayDelivered));
  ok(S.stats.delivered === 1, 'dayDelivered: το σύνολο δεν μηδενίζεται', String(S.stats.delivered));

  var S2 = C.deserialize(C.serialize(S));
  ok(S2.dayDelivered === 0, 'dayDelivered: διατηρείται στο save/load', String(S2.dayDelivered));
  var old = C.deserialize(JSON.stringify({ day: 2, cash: 10 }));
  ok(old.dayDelivered === 0, 'dayDelivered: παλιό save → 0', String(old.dayDelivered));
})();

/* ---------- 45. σύνοψη ημέρας: έσοδα / έξοδα / καθαρό ---------- */
(function () {
  var S = C.newGame(239);
  ok(S.dayRevenue === 0, 'summary: dayRevenue ξεκινά 0', String(S.dayRevenue));

  // δύο παραδόσεις στην ημέρα
  var o1 = C.makeOrder(S, 'center', 'suburbs', 'standard', null);
  var o2 = C.makeOrder(S, 'center', 'suburbs', 'standard', null);
  S.orders.push(o1, o2);
  var c = S.staff[0];
  C.assignOrder(S, o1.id, c.id);
  C.assignOrder(S, o2.id, c.id);
  S.time = 30;
  o1.eta = C.absOf(S);
  o2.eta = C.absOf(S);
  C.processDeliveries(S);
  var dayRev = S.dayRevenue;
  ok(dayRev > 0, 'summary: dayRevenue μεγαλώνει με παραδόσεις', String(dayRev));
  ok(S.dayDelivered === 2, 'summary: 2 παραδόσεις στην ημέρα', String(S.dayDelivered));

  var rep = C.endDay(S);
  ok(rep.revenue === dayRev, 'summary: rep.revenue = έσοδα ημέρας', rep.revenue + ' vs ' + dayRev);
  ok(rep.delivered === 2, 'summary: rep.delivered = παραδόσεις ημέρας', String(rep.delivered));
  var exp = rep.salaries + rep.upkeep + rep.rent + rep.fuel + rep.interest + rep.penalties;
  ok(rep.expenses === exp, 'summary: rep.expenses = άθροισμα εξόδων', rep.expenses + ' vs ' + exp);
  ok(rep.expenses > 0, 'summary: υπάρχουν έξοδα', String(rep.expenses));
  ok(rep.net === rep.passive - rep.expenses, 'summary: net = passive - expenses', rep.net + ' vs ' + (rep.passive - rep.expenses));
  ok(S.dayRevenue === 0, 'summary: dayRevenue μηδενίζεται στη νέα ημέρα', String(S.dayRevenue));
  ok(S.lastDayReport === rep, 'summary: το report μένει στο state');

  // save/load κρατά το dayRevenue
  S.dayRevenue = 777;
  var S2 = C.deserialize(C.serialize(S));
  ok(S2.dayRevenue === 777, 'summary: dayRevenue στο save/load', String(S2.dayRevenue));
  var old = C.deserialize(JSON.stringify({ day: 4, cash: 10 }));
  ok(old.dayRevenue === 0, 'summary: παλιό save → dayRevenue 0', String(old.dayRevenue));
})();

/* ---------- 46. needsService ---------- */
(function () {
  var S = C.newGame(241);
  var v = S.fleet[0];
  ok(C.needsService(v) === false, 'service: καινούργιο όχημα δεν χρειάζεται service', String(v.condition));
  v.condition = 59;
  ok(C.needsService(v) === true, 'service: condition < 60 → χρειάζεται');
  v.condition = 60;
  ok(C.needsService(v) === false, 'service: condition 60 → όχι ακόμη');
  v.condition = 100;
  v.broken = true;
  ok(C.needsService(v) === true, 'service: βλάβη → χρειάζεται');
  ok(C.needsService(null) === false, 'service: null → false');
  v.broken = false;
  v.condition = 20;
  C.serviceVehicle(S, v.id);
  ok(C.needsService(v) === false, 'service: μετά το service δεν χρειάζεται', String(v.condition));
})();

/* ---------- report ---------- */
console.log('\n=== TENDA COURIER · ENGINE TESTS ===');
console.log('PASS: ' + pass + '   FAIL: ' + fail);
if (fail) {
  console.log('\nFailures:');
  fails.forEach(function (f) { console.log('  ✗ ' + f); });
  process.exit(1);
} else {
  console.log('Όλα τα engine tests πέρασαν ✓');
}

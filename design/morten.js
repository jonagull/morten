// Morten sprite v4: big head with big white eyes, chunky front paws on two big 3D keys,
// body tucked behind the keys. The pupils are drawn by the app so they follow the cursor.
var W = 40, H = 42, OX = 2, OY = 13;   // 13 rows of headroom for bubbles, hearts and the X
var C = { w: '#FBF8F3', s: '#D9CEC2', t: '#C9803F', T: '#8E4F22', k: '#1E1412', o: '#FFFFFF', p: '#EF7C86', bl: '#F4A7B0',
  g: '#B4B4BB', h: '#E2E2E8', G: '#6E6E76', GD: '#55555C', out: '#2B1D16', stick: '#F4F1EC', red: '#FF4843', redHi: '#FF9A8F', spark: '#F5B83D',
  zz: '#9AA6AE', hot: '#FFD9CC', dot: '#501132', dotOff: '#B9AEB4' };
var EYE = 5, PUPIL = 2;
// top-left of each 5x5 eye white, in final grid coords
var EYES = [[6 + OX, 4 + OY], [15 + OX, 4 + OY]];
function grid() { var g = []; for (var y = 0; y < H; y++) g.push(new Array(W).fill(null)); return g; }
function put(g, x, y, c) { x += OX; y += OY; if (x >= 0 && y >= 0 && x < W && y < H) g[y][x] = c; }
function rect(g, x, y, w, h, c) { for (var j = 0; j < h; j++) for (var i = 0; i < w; i++) put(g, x + i, y + j, c); }
function ell(g, cx, cy, rx, ry, c) { for (var y = Math.floor(cy - ry); y <= Math.ceil(cy + ry); y++) for (var x = Math.floor(cx - rx); x <= Math.ceil(cx + rx); x++) { var a = (x + 0.5 - cx) / rx, b = (y + 0.5 - cy) / ry; if (a * a + b * b <= 1) put(g, x, y, c); } }
function ring(g, col) { var o = g.map(function (r) { return r.slice(); }); for (var y = 0; y < H; y++) for (var x = 0; x < W; x++) { if (g[y][x]) continue; if ((y > 0 && g[y - 1][x]) || (y < H - 1 && g[y + 1][x]) || g[y][x - 1] || g[y][x + 1]) o[y][x] = col; } return o; }
function over(d, s) { for (var y = 0; y < H; y++) for (var x = 0; x < W; x++) if (s[y][x]) d[y][x] = s[y][x]; }
function lay(dst, g) { over(dst, ring(g, C.out)); }

// paw foot bottom row for each pose
var FOOT = { down: 21, up: 17, rest: 19 };

// s: {mode: idle|typing|working|done|alert|sleep, hot, paw: 0|1, t, look: [dx,dy] (0..3) or null}
function drawMorten(s) {
  var m = s.hot ? 'hot' : s.mode, t = s.t || 0, fur = m === 'hot' ? C.hot : C.w;
  var typing = m === 'typing' || m === 'hot';
  var poseL = typing ? (s.paw === 0 ? 'down' : 'up') : (m === 'done' ? 'down' : 'rest');
  var poseR = typing ? (s.paw === 1 ? 'down' : 'up') : (m === 'done' ? 'down' : 'rest');
  var arm = s.arm || '';          // '', 'chin', 'scratch', 'hold'
  var rawL = arm === 'hold', rawR = arm !== '';
  var nod = m === 'sleep' ? 1 : (s.nod || 0);
  var wheel = s.scroll !== undefined, dangle = !!s.dangle;
  var out = grid();

  // body behind: rump, hind leg, tail
  var b = grid();
  ell(b, 25, 15, 8.5, 6, fur);
  ell(b, 29, 12, 2.4, 1.6, C.t);
  rect(b, 29, 19, 4, 6, fur); rect(b, 28, 24, 5, 1, fur);
  var wag = (m === 'done' || typing || s.wag) ? t % 2 : 0;
  rect(b, 32 + wag, 3, 3, 7, fur); rect(b, 32 + wag, 3, 3, 2, C.t);
  lay(out, b);

  // front legs (chunky), with chest between
  var legs = grid();
  rect(legs, 9, 12, 8, dangle ? 3 : 5, fur);
  function leg(x, pose) {
    var foot = dangle ? 26 : FOOT[pose];
    rect(legs, x, 12, 4, foot - 13, fur);
    rect(legs, x - 1, foot - 1, 6, 2, fur);          // big paw
    put(legs, x + 1, foot, C.s); put(legs, x + 3, foot, C.s);   // toes
  }
  if (!rawL) leg(6, poseL); else rect(legs, 6, 12, 4, 4, fur);
  if (!rawR) leg(16, poseR); else rect(legs, 16, 12, 4, 4, fur);
  lay(out, legs);
  [[10, poseL, rawL], [15, poseR, rawR]].forEach(function (p) { if (p[2] || dangle) return; for (var y = 15; y < FOOT[p[1]] - 1; y++) put(out, p[0], y, C.s); });

  // two big 3D keys in front of the body
  var keys = grid();
  function key(x, pose) {
    var w = 13;
    if (pose === 'down') { rect(keys, x, 22, w, 1, C.h); rect(keys, x, 23, w, 1, C.g); rect(keys, x, 24, w, 1, C.G); }
    else { rect(keys, x, 20, w, 1, C.h); rect(keys, x, 21, w, 1, C.g); rect(keys, x, 22, w, 2, C.G); rect(keys, x, 24, w, 1, C.GD); }
  }
  if (!dangle && !wheel) { key(1, poseL); key(15, poseR); }
  if (wheel) { rect(keys, 1, 22, 27, 1, C.h); rect(keys, 1, 23, 27, 1, C.G); rect(keys, 1, 24, 27, 1, C.GD); }  // desk
  lay(out, keys);
  // paws that sit on a key are drawn over its top edge
  var pw = grid();
  [[6, poseL, rawL], [16, poseR, rawR]].forEach(function (p) {
    if (p[1] === 'up' || p[2] || dangle) return;
    var foot = FOOT[p[1]];
    rect(pw, p[0] - 1, foot - 1, 6, 2, fur); rect(pw, p[0], foot - 2, 4, 1, fur);
    put(pw, p[0] + 1, foot, C.s); put(pw, p[0] + 3, foot, C.s);
  });
  lay(out, pw);
  if (wheel) {
    // a computer mouse between his paws; the wheel's ridges roll with the scroll
    var ms = grid();
    ell(ms, 12.5, 21, 5.4, 4, C.o); rect(ms, 8, 21, 10, 3, C.o);
    rect(ms, 12, 21, 1, 3, C.s);
    rect(ms, 11, 16, 3, 6, C.k); rect(ms, 11, 17, 3, 4, C.h);
    var ph = ((s.scroll % 2) + 2) % 2;
    for (var ry = 17 + ph; ry < 21; ry += 2) rect(ms, 11, ry, 3, 1, C.G);
    lay(out, ring(ms, C.out));
  }

  // head
  var hd = grid(), y0 = nod;
  ell(hd, 12.5, 7 + y0, 10, 7.6, fur);
  [[3, 0, 6], [2, 1, 7], [2, 2, 6], [2, 3, 5], [2, 4, 3]].forEach(function (r) { for (var x = r[0]; x < r[0] + r[2]; x++) { var c = r[1] <= 1 ? C.T : C.t; put(hd, x, r[1] - 1 + y0, c); put(hd, 24 - x, r[1] - 1 + y0, c); } });
  ell(hd, 8.5, 6.5 + y0, 4.4, 4.2, C.t); ell(hd, 17.5, 6.5 + y0, 4.4, 4.2, C.t);
  rect(hd, 12, 0 + y0, 2, 9, fur);
  var blink = (m === 'idle' || m === 'typing' || m === 'working' || m === 'alert') && t > 0 && t % 36 < 2;
  EYES.forEach(function (e, i) {
    var x = e[0] - OX, y = e[1] - OY + y0;
    if (s.eyes === 'swirl') { rect(hd, x, y, 5, 5, C.o); put(hd, x, y, C.t); put(hd, x + 4, y, C.t); put(hd, x, y + 4, C.t); put(hd, x + 4, y + 4, C.t);
      var sw = [[1, 1], [2, 1], [3, 1], [3, 2], [3, 3], [2, 3], [1, 3], [1, 2], [2, 2]]; var k = (t + i * 3) % 4;
      sw.forEach(function (q, n) { if ((n + k) % 4 !== 3) put(hd, x + q[0], y + q[1], C.k); }); }
    else if (s.eyes === 'happy') { put(hd, x, y + 3, C.k); put(hd, x + 1, y + 2, C.k); put(hd, x + 2, y + 1, C.k); put(hd, x + 3, y + 2, C.k); put(hd, x + 4, y + 3, C.k); }
    else if (s.eyes === 'sleepy') { rect(hd, x, y + 2, 5, 3, C.o); put(hd, x, y + 4, C.t); put(hd, x + 4, y + 4, C.t); rect(hd, x, y + 2, 5, 1, C.k); rect(hd, x + 2, y + 3, 2, 2, C.k); }
    else if (s.eyes === 'sad') { rect(hd, x, y + 1, 5, 4, C.o); put(hd, x, y + 4, C.t); put(hd, x + 4, y + 4, C.t);
      if (i === 0) { put(hd, x, y + 1, C.k); put(hd, x + 1, y + 1, C.k); put(hd, x + 2, y, C.k); put(hd, x + 3, y, C.k); put(hd, x + 4, y - 1, C.k); }
      else { put(hd, x + 4, y + 1, C.k); put(hd, x + 3, y + 1, C.k); put(hd, x + 2, y, C.k); put(hd, x + 1, y, C.k); put(hd, x, y - 1, C.k); }
      rect(hd, x + 1 + (i === 0 ? 1 : 0), y + 3, 2, 2, C.k); }
    else if (s.eyes === 'wide') { rect(hd, x, y, 5, 5, C.o); put(hd, x, y, C.t); put(hd, x + 4, y, C.t); put(hd, x, y + 4, C.t); put(hd, x + 4, y + 4, C.t); put(hd, x + 2, y + 2, C.k); }
    else if (s.eyes === 'squeeze') { var a2 = i === 0 ? x : x + 4, d2 = i === 0 ? 1 : -1; put(hd, a2, y + 1, C.k); put(hd, a2 + d2, y + 2, C.k); put(hd, a2 + 2 * d2, y + 2, C.k); put(hd, a2 + d2 * 3, y + 2, C.k); put(hd, a2, y + 3, C.k); }
    else if (m === 'sleep' || blink) { rect(hd, x, y + 3, 5, 1, C.k); put(hd, x - 1, y + 2, C.k); put(hd, x + 5, y + 2, C.k); }
    else if (m === 'done') { put(hd, x, y + 3, C.k); put(hd, x + 1, y + 2, C.k); put(hd, x + 2, y + 1, C.k); put(hd, x + 3, y + 2, C.k); put(hd, x + 4, y + 3, C.k); }
    else if (m === 'hot') { var a = i === 0 ? x : x + 4, d = i === 0 ? 1 : -1; put(hd, a, y, C.k); put(hd, a + d, y + 1, C.k); put(hd, a + 2 * d, y + 2, C.k); put(hd, a + d, y + 3, C.k); put(hd, a, y + 4, C.k); }
    else {
      rect(hd, x, y, 5, 5, C.o);
      put(hd, x, y, C.t); put(hd, x + 4, y, C.t); put(hd, x, y + 4, C.t); put(hd, x + 4, y + 4, C.t);  // round it
      if (s.look) rect(hd, x + s.look[0], y + s.look[1], 2, 2, C.k);
    }
  });
  rect(hd, 11, 11 + y0, 3, 1, C.k); put(hd, 12, 12 + y0, C.k);
  if (m === 'done' || m === 'hot') { rect(hd, 11, 13 + y0, 3, 1, C.k); put(hd, 12, 14 + y0, C.p); }
  else if (s.mouth === 'yawn') { rect(hd, 10, 13 + y0, 5, 4, C.k); rect(hd, 11, 15 + y0, 3, 2, C.p); }
  else if (s.mouth === 'bark') { rect(hd, 10, 13 + y0, 5, 3, C.k); rect(hd, 11, 15 + y0, 3, 1, C.p); }
  else if (s.mouth === 'o') { rect(hd, 11, 13 + y0, 3, 2, C.k); }
  else if (s.mouth === 'smile') { rect(hd, 11, 13 + y0, 3, 1, C.k); put(hd, 12, 14 + y0, C.p); }
  else if (s.mouth === 'hmm') { rect(hd, 11, 13 + y0, 3, 1, C.k); }
  else if (s.mouth === 'wobble') { put(hd, 10, 14 + y0, C.k); put(hd, 11, 13 + y0, C.k); put(hd, 12, 14 + y0, C.k); put(hd, 13, 13 + y0, C.k); put(hd, 14, 14 + y0, C.k); }
  else if (m === 'alert') { put(hd, 12, 13 + y0, C.k); put(hd, 12, 14 + y0, C.k); }
  else if (m !== 'sleep') { put(hd, 11, 13 + y0, C.k); put(hd, 13, 13 + y0, C.k); }
  var bl = m === 'hot' || m === 'done' || s.blush ? C.p : C.bl;
  rect(hd, 3, 11 + y0, 2, 1, bl); rect(hd, 20, 11 + y0, 2, 1, bl);
  lay(out, hd);
  if (arm) {
    var am = grid(), up = (t % 4 < 2) ? 0 : 1;
    if (arm === 'chin') { rect(am, 18, 13, 4, 4, fur); rect(am, 14, 12, 7, 3, fur); put(am, 15, 14, C.s); put(am, 17, 14, C.s); put(am, 19, 14, C.s); }
    if (arm === 'scratch') { rect(am, 22, 0 + up, 3, 13 - up, fur); rect(am, 16, -4 + up, 8, 4, fur); put(am, 17, -1 + up, C.s); put(am, 19, -1 + up, C.s); put(am, 21, -1 + up, C.s); }
    if (arm === 'hold') {
      rect(am, -1, 4, 3, 10, fur); rect(am, -2, -1 + up, 6, 5, fur); put(am, 0, 3 + up, C.s); put(am, 2, 3 + up, C.s); put(am, 3, 1 + up, C.s);
      rect(am, 23, 4, 3, 10, fur); rect(am, 21, -1 + (1 - up), 6, 5, fur); put(am, 22, 4 - up, C.s); put(am, 24, 4 - up, C.s); put(am, 21, 2 - up, C.s);
    }
    lay(out, am);
  }
  return out;
}
function overlay(g, s) {
  var m = s.hot ? 'hot' : s.mode, t = s.t || 0;
  function bubble() { var wb = grid(); rect(wb, 23, -4, 12, 6, C.o); rect(wb, 24, -5, 10, 1, C.o); rect(wb, 24, 2, 10, 1, C.o); put(wb, 24, 3, C.o); over(g, ring(wb, C.out)); }
  if (m === 'alert') { bubble(); rect(g, 28, -4, 2, 4, C.red); rect(g, 28, 1, 2, 1, C.red); }
  else if (m === 'working' && !s.fx) { bubble(); [25, 28, 31].forEach(function (x, i) { var up = Math.floor((t % 6) / 2) === i; rect(g, x, up ? -3 : -2, 2, 2, up ? C.dot : C.dotOff); }); }
  else if (m === 'sleep') { var f = Math.floor(t / 4) % 2; [[24, 1 - f], [28, -3 - f]].forEach(function (p) { rect(g, p[0], p[1] + 1, 3, 1, C.zz); put(g, p[0] + 1, p[1] + 2, C.zz); rect(g, p[0], p[1] + 3, 3, 1, C.zz); }); }
  else if (m === 'done' && t % 4 < 2) { [[0, 2], [25, -2], [36, 8]].forEach(function (p) { put(g, p[0], p[1], C.spark); put(g, p[0] - 1, p[1], C.spark); put(g, p[0] + 1, p[1], C.spark); put(g, p[0], p[1] - 1, C.spark); put(g, p[0], p[1] + 1, C.spark); }); }
  if (m === 'hot') {
    [[5, -2], [13, -3]].forEach(function (p, i) { put(g, p[0] + ((t + i) % 2), p[1] + ((t + i) % 2), C.zz); });
    // big shaking "!!" beside his head, sticker-outlined
    var ex = grid(), j = t % 2;
    [[25, j], [31, 1 - j]].forEach(function (p) {
      rect(ex, p[0], p[1] - 8, 4, 7, C.red);      // bar
      rect(ex, p[0], p[1] + 0, 4, 3, C.red);      // dot
      rect(ex, p[0], p[1] - 8, 1, 6, C.redHi);    // highlight
    });
    over(g, ring(ex, C.out));
  }
  return g;
}
function extra(g, s) {
  var t = s.t || 0, fx = s.fx || '';
  function cloud(x, y) { var c = grid(); ell(c, x + 6, y + 3, 6.5, 3.6, C.o); ell(c, x + 3, y + 1.5, 3, 2.2, C.o); ell(c, x + 9, y + 1, 3.2, 2.4, C.o); over(g, ring(c, C.out)); }
  if (fx === 'think') {
    var pf = grid(); rect(pf, 21, 0, 2, 2, C.o); rect(pf, 23, -3, 2, 2, C.o); over(g, ring(pf, C.out));
    cloud(22, -13);
    var ph = t % 8, gear = ph < 4;
    if (gear) { var o = ph % 2; [[28, -12], [28, -8], [26, -10], [30, -10]].forEach(function (q) { rect(g, q[0], q[1], 2, 2, C.dot); });
      if (o) { [[26, -12], [30, -12], [26, -8], [30, -8]].forEach(function (q) { put(g, q[0] + (q[0] > 28 ? 1 : 0), q[1] + (q[1] > -10 ? 1 : 0), C.dot); }); }
      rect(g, 28, -10, 2, 2, C.o); }
    else { rect(g, 27, -13, 4, 3, ph % 2 ? C.spark : '#FFE7A0'); rect(g, 26, -12, 1, 1, ph % 2 ? C.spark : '#FFE7A0'); rect(g, 31, -12, 1, 1, ph % 2 ? C.spark : '#FFE7A0'); rect(g, 28, -10, 2, 1, C.dot); rect(g, 28, -9, 2, 1, C.dotOff); if (ph % 2) { put(g, 24, -13, C.spark); put(g, 34, -13, C.spark); put(g, 29, -15, C.spark); } }
  }
  if (fx === 'question') {
    var q = grid(), bob = t % 4 < 2 ? 0 : 1;
    rect(q, 27, -14 + bob, 5, 2, C.red); rect(q, 31, -12 + bob, 2, 3, C.red); rect(q, 29, -10 + bob, 3, 2, C.red); rect(q, 29, -8 + bob, 2, 2, C.red); rect(q, 29, -5 + bob, 2, 2, C.red);
    rect(q, 26, -13 + bob, 2, 2, C.red);
    over(g, ring(q, C.out));
  }
  if (fx === 'orbit') {
    for (var k = 0; k < 4; k++) {
      var a = (t / 6 + k / 4) * Math.PI * 2, rx = 15, ry = 5;
      var x = Math.round(12 + rx * Math.cos(a)), y = Math.round(-6 + ry * Math.sin(a));
      rect(g, x, y, 2, 2, k === 0 ? C.red : C.spark);
    }
  }
  if (fx === 'sweat') {
    var d = t % 6; put(g, 22, 2 + d, '#8EC5FF'); rect(g, 21, 3 + d, 3, 2, '#8EC5FF'); put(g, 22, 3 + d, '#D8ECFF');
    var st = grid(); ell(st, 12, -10, 9, 2.8, '#5C5C66'); ell(st, 7, -11.5, 4, 2.4, '#5C5C66'); ell(st, 16, -12, 4.5, 2.6, '#5C5C66'); over(g, ring(st, C.out));
    if (t % 6 < 3) { put(g, 9, -7, C.spark); put(g, 10, -6, C.spark); put(g, 9, -5, C.spark); put(g, 10, -4, C.spark); }
    [[6, -6], [15, -5], [19, -6]].forEach(function (p, i) { put(g, p[0], p[1] + ((t + i) % 4), '#8EC5FF'); });
  }
  if (fx === 'code') {
    var chars = [[0, '{'], [1, '}'], [2, ';'], [3, '<'], [4, '/'], [5, '>']];
    for (var k2 = 0; k2 < 3; k2++) {
      var life = (t + k2 * 3) % 9, xs = [-1, 24, 11][k2], y2 = (k2 === 2 ? -1 : 8) - life * 2;
      if (y2 > -16) { var c2 = [C.spark, '#8EC5FF', C.p][k2]; rect(g, xs + (k2 === 1 ? 2 : 0), y2, 2, 2, c2); }
    }
  }
  if (fx === 'arrows') {
    var dir = s.dir || 1, sp = s.scroll || 0;
    for (var a2 = 0; a2 < 2; a2++) {
      var yy = 6 + ((sp * 2 + a2 * 7) % 14) * dir + (dir < 0 ? 14 : 0) - (dir < 0 ? 0 : 0);
      yy = dir > 0 ? 2 + ((sp * 2 + a2 * 7) % 14) : 16 - ((sp * 2 + a2 * 7) % 14);
      [-1, 0, 1].forEach(function (dx) { put(g, 37 + dx, yy - dir * Math.abs(dx), C.spark); put(g, 37 + dx, yy - dir * Math.abs(dx) + dir, C.spark); });
    }
  }
  if (fx === 'hearts') {
    for (var h = 0; h < 3; h++) {
      var life = (t + h * 4) % 12, hx = [27, 33, 30][h] + (life % 4 < 2 ? 0 : 1), hy = 6 - life;
      if (life < 10) { var hc = grid(); put(hc, hx, hy, C.red); put(hc, hx + 2, hy, C.red); rect(hc, hx, hy + 1, 3, 1, C.red); put(hc, hx + 1, hy + 2, C.red); put(hc, hx, hy, C.redHi); over(g, ring(hc, C.out)); }
    }
  }
  if (fx === 'zzz') { var zz = t % 8; if (zz < 6) { var zy = 2 - zz; rect(g, 26, zy, 4, 1, C.zz); put(g, 28, zy + 1, C.zz); put(g, 27, zy + 2, C.zz); rect(g, 26, zy + 3, 4, 1, C.zz); } }
  if (fx === 'swing' && s.cursor) {
    var cur = grid(), cx0 = 11, cy0 = -9;
    for (var r2 = 0; r2 < 7; r2++) rect(cur, cx0, cy0 + r2, Math.min(r2 + 1, 5), 1, C.o);
    rect(cur, cx0 + 2, cy0 + 7, 2, 2, C.o);
    over(g, ring(cur, C.k));
  }
  if (fx === 'swing') {
    [[-1, 8], [-1, 13], [36, 9], [36, 14]].forEach(function (p, i) { if ((t + i) % 4 < 2) rect(g, p[0], p[1], 2, 1, C.zz); });
  }
  if (fx === 'oops') {
    var ob = grid(); ell(ob, 31, -5, 6, 5, C.o); rect(ob, 26, -1, 3, 2, C.o); over(g, ring(ob, C.out));
    var sh = t % 4 < 2 ? 0 : 1;
    for (var d3 = 0; d3 < 5; d3++) { rect(g, 29 + d3 + sh, -7 + d3, 1, 1, C.red); put(g, 30 + d3 + sh, -7 + d3, C.red); rect(g, 33 - d3 + sh, -7 + d3, 1, 1, C.red); put(g, 34 - d3 + sh, -7 + d3, C.red); }
    if (t % 6 < 4) { put(g, 6, 7, '#8EC5FF'); rect(g, 5, 8 + (t % 6 < 2 ? 0 : 1), 2, 2, '#8EC5FF'); }
  }
  if (fx === 'woof') {
    var on = t % 4 < 2;
    if (on) {
      [[26, 3, 4], [29, 1, 8], [32, -1, 12]].forEach(function (p) { var wv = grid(); rect(wv, p[0] + 1, p[1] + 1, 1, p[2], C.red); put(wv, p[0], p[1], C.red); put(wv, p[0], p[1] + p[2] + 1, C.red); over(g, ring(wv, C.out)); });
    }
  }
  if (fx === 'confetti') {
    var cols = [C.red, C.spark, '#8EC5FF', '#4CC38A', C.p];
    for (var c3 = 0; c3 < 12; c3++) { var cx = (c3 * 7 + 3) % 40, cy = ((t + c3 * 5) % 30) - 14; rect(g, cx, cy, (c3 % 2) + 1, 1 + ((c3 + 1) % 2), cols[c3 % 5]); }
  }
  return g;
}
function render(s) {
  var g = extra(overlay(ring(drawMorten(s), C.stick), s), s);
  if ((s.mode === 'done' || s.hop) && Math.floor((s.t || 0) / 2) % 2 === 0) { g = g.slice(2).concat([new Array(W).fill(null), new Array(W).fill(null)]); }
  if (s.shift) g = g.map(function (row) { var r = new Array(W).fill(null); for (var x = 0; x < W; x++) { var nx = x + s.shift; if (nx >= 0 && nx < W) r[nx] = row[x]; } return r; });
  return g;
}


if (typeof module !== 'undefined') module.exports = { render: render, W: W, H: H, EYES: EYES, EYE: EYE, PUPIL: PUPIL };

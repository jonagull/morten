// Renders design/morten.js into horizontal PNG strips: assets/sprites/<state>.png (40x42 frames, transparent).
var M = require('../design/morten.js'), zlib = require('zlib'), fs = require('fs'), path = require('path');
var OUT = path.join(__dirname, '..', 'assets', 'sprites');
var SHEETS = {
  idle: [{ mode: 'idle', t: 3 }, { mode: 'idle', t: 37 }],
  typing: [{ mode: 'typing', paw: 0, t: 3 }, { mode: 'typing', paw: 1, t: 3 }],
  hot: [{ mode: 'typing', paw: 0, t: 3, hot: true }, { mode: 'typing', paw: 1, t: 4, hot: true }],
  working: [2, 3, 4, 5, 6, 7].map(function (t) { return { mode: 'working', t: t }; }),
  done: [0, 1, 2, 3].map(function (t) { return { mode: 'done', t: t }; }),
  alert: [{ mode: 'alert', t: 3 }],
  sleep: [{ mode: 'sleep', t: 0 }, { mode: 'sleep', t: 4 }],
  // pupils for these are drawn by the app (eyes stay white)
  scroll_down: [0, 1].map(function (i) { return { mode: 'idle', t: i, scroll: i, dir: 1, fx: 'arrows', nod: 1 }; })
    .concat([2, 3, 4, 5, 6].map(function (i) { return { mode: 'idle', t: i, scroll: i, dir: 1, fx: 'arrows', nod: 1 }; })),
  scroll_up: [0, 1, 2, 3, 4, 5, 6].map(function (i) { return { mode: 'idle', t: i, scroll: -i, dir: -1, fx: 'arrows' }; }),
  scroll_fast: [0, 1, 2, 3].map(function (i) { return { mode: 'idle', t: i, scroll: i * 2, dir: 1, fx: 'arrows', eyes: 'swirl', mouth: 'wobble' }; }),
  pet: [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11].map(function (t) { return { mode: 'idle', t: t, eyes: 'happy', blush: true, wag: true, fx: 'hearts', mouth: 'smile' }; }),
  drag: [0, 1, 0, -1].map(function (sh, t) { return { mode: 'idle', t: t, dangle: true, eyes: 'wide', mouth: 'o', fx: 'swing', shift: sh }; }),
  failed: [0, 1, 2, 3, 4, 5].map(function (t) { return { mode: 'idle', t: t, eyes: 'sad', mouth: 'wobble', fx: 'oops' }; })
};
function crc(b) { var c, t = []; for (var n = 0; n < 256; n++) { c = n; for (var k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; } var x = 0xFFFFFFFF; for (var i = 0; i < b.length; i++) x = t[(x ^ b[i]) & 0xFF] ^ (x >>> 8); return (x ^ 0xFFFFFFFF) >>> 0; }
function chunk(ty, d) { var l = Buffer.alloc(4); l.writeUInt32BE(d.length); var td = Buffer.concat([Buffer.from(ty), d]); var c = Buffer.alloc(4); c.writeUInt32BE(crc(td)); return Buffer.concat([l, td, c]); }
Object.keys(SHEETS).forEach(function (name) {
  var fr = SHEETS[name].map(M.render), W = M.W, H = M.H, tw = W * fr.length;
  var buf = Buffer.alloc((tw * 4 + 1) * H);
  for (var y = 0; y < H; y++) { var o = y * (tw * 4 + 1); buf[o++] = 0;
    for (var x = 0; x < tw; x++) { var c = fr[Math.floor(x / W)][y][x % W];
      if (c) { buf[o++] = parseInt(c.slice(1, 3), 16); buf[o++] = parseInt(c.slice(3, 5), 16); buf[o++] = parseInt(c.slice(5, 7), 16); buf[o++] = 255; } else o += 4; } }
  var ih = Buffer.alloc(13); ih.writeUInt32BE(tw, 0); ih.writeUInt32BE(H, 4); ih[8] = 8; ih[9] = 6;
  fs.writeFileSync(path.join(OUT, name + '.png'), Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk('IHDR', ih), chunk('IDAT', zlib.deflateSync(buf)), chunk('IEND', Buffer.alloc(0))]));
});
fs.writeFileSync(path.join(OUT, 'meta.json'), JSON.stringify({ frame: [M.W, M.H], eyes: M.EYES, eye: M.EYE, pupil: M.PUPIL }));
console.log('sprites written to ' + OUT);

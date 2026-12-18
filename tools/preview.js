var M = require('../design/morten.js'), zlib = require('zlib'), fs = require('fs');
var states = JSON.parse(process.argv[3]);
var S = 10, imgs = states.map(M.render), W = M.W, H = M.H;
var tw = W * S * imgs.length, th = H * S, buf = Buffer.alloc((tw * 3 + 1) * th);
function hex(c) { return [parseInt(c.slice(1, 3), 16), parseInt(c.slice(3, 5), 16), parseInt(c.slice(5, 7), 16)]; }
for (var y = 0; y < th; y++) { var o = y * (tw * 3 + 1); buf[o++] = 0;
  for (var x = 0; x < tw; x++) { var i = Math.floor(x / (W * S)), c = imgs[i][Math.floor(y / S)][Math.floor((x % (W * S)) / S)];
    var rgb = c ? hex(c) : ((x % 40 === 0 || y % 40 === 0) ? [34, 34, 38] : [18, 18, 20]); if (!c && x % (W * S) === 0) rgb = [60, 60, 66];
    buf[o++] = rgb[0]; buf[o++] = rgb[1]; buf[o++] = rgb[2]; } }
function chunk(t, d) { var l = Buffer.alloc(4); l.writeUInt32BE(d.length); var td = Buffer.concat([Buffer.from(t), d]); var c = Buffer.alloc(4); c.writeUInt32BE(zlib.crc32 ? zlib.crc32(td) >>> 0 : crc(td)); return Buffer.concat([l, td, c]); }
function crc(b) { var c, t = []; for (var n = 0; n < 256; n++) { c = n; for (var k = 0; k < 8; k++) c = c & 1 ? 0xEDB88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; } var x = 0xFFFFFFFF; for (var i = 0; i < b.length; i++) x = t[(x ^ b[i]) & 0xFF] ^ (x >>> 8); return (x ^ 0xFFFFFFFF) >>> 0; }
var ih = Buffer.alloc(13); ih.writeUInt32BE(tw, 0); ih.writeUInt32BE(th, 4); ih[8] = 8; ih[9] = 2;
fs.writeFileSync(process.argv[2], Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), chunk('IHDR', ih), chunk('IDAT', zlib.deflateSync(buf)), chunk('IEND', Buffer.alloc(0))]));

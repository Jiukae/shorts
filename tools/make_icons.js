// Renders the end-card / quiz icons into assets/icons/ (transparent PNG) with the pre-installed Chromium.
//   youtube.png    red rounded play button (YouTube-style subscribe icon, drawn here)
//   subscribe.png  red "구독" button (Pretendard Black, SIL OFL)
//   like.png       blue round badge with a thumbs-up (Material Design Icons "thumb-up",
//                  Pictogrammers, Apache 2.0)
// Usage: node tools/make_icons.js
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');

const ROOT = path.join(__dirname, '..');
// embedded as a data URL: a page made with setContent may not load file:// fonts
const FONT = 'data:font/otf;base64,' + fs.readFileSync(path.join(ROOT, 'assets/fonts/Pretendard-Black.otf')).toString('base64');
const THUMB = 'M23 10a2 2 0 0 0-2-2h-6.32l.96-4.57c.02-.1.03-.21.03-.32 0-.41-.17-.79-.44-1.06L14.17 1 7.59 7.58C7.22 7.95 7 8.45 7 9v10a2 2 0 0 0 2 2h9c.83 0 1.54-.5 1.84-1.22l3.02-7.05c.09-.23.14-.47.14-.73zM1 21h4V9H1z';
const SHADOW = 'filter: drop-shadow(0 8px 10px rgba(0,0,0,.55));';

const ICONS = [
  // YouTube-style play button for the quiz's "구독" answer (drawn here, not the official file)
  { name: 'youtube', w: 420, h: 320, html: `
    <svg width="420" height="320" viewBox="0 0 420 320" style="${SHADOW}">
      <rect x="22" y="22" width="376" height="266" rx="76" fill="#111"/>
      <rect x="34" y="34" width="352" height="242" rx="66" fill="#FF0000"/>
      <path d="M170 98 L170 212 L268 155 Z" fill="#fff" stroke="#fff" stroke-width="10" stroke-linejoin="round"/>
    </svg>` },
  { name: 'subscribe', w: 560, h: 280, html: `
    <div style="position:absolute;left:30px;top:30px;width:500px;height:210px;box-sizing:border-box;
                border-radius:105px;background:#FF2B2B;border:14px solid #111;${SHADOW}
                display:flex;align-items:center;justify-content:center;
                font-family:P;font-size:132px;color:#fff;letter-spacing:4px;padding-bottom:8px">구독</div>` },
  { name: 'like', w: 480, h: 480, html: `
    <svg width="480" height="480" viewBox="0 0 480 480" style="${SHADOW}">
      <circle cx="240" cy="236" r="200" fill="#111"/>
      <circle cx="240" cy="236" r="186" fill="#2F7BFF"/>
      <path d="${THUMB}" fill="#fff" transform="translate(126 122) scale(9.5)"/>
    </svg>` },
];

(async () => {
  const browser = await chromium.launch();
  for (const ic of ICONS) {
    const page = await browser.newPage({ viewport: { width: ic.w, height: ic.h } });
    await page.setContent(`<html><head><style>@font-face{font-family:P;src:url('${FONT}')}</style></head>
      <body style="margin:0;background:transparent;position:relative">${ic.html}</body></html>`);
    await page.evaluate(() => document.fonts.ready);
    await page.screenshot({ path: path.join(ROOT, 'assets/icons', `${ic.name}.png`), omitBackground: true });
    console.log(ic.name);
    await page.close();
  }
  await browser.close();
})();

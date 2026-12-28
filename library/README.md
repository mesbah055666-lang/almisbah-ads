# المكتبات الإبداعية (Creative Library)

كل ما يستخدمه المحرك لتصميم الإعلانات محفوظ هنا كبيانات، مو ككود. عشان كذا تضيف قالب أو حركة جديدة **بإضافة ملف**، وما يحتاج تعدّل أي شي في المحرك.
أسهل طريقة إنك تستخدم **استوديو المكتبات** في التطبيق: افتح الإعدادات ← المكتبات الإبداعية ← Creative Studio.

| المجلد | محتواه |
|---|---|
| `packs/*.json` | حزم فيها عناصر كثيرة في ملف واحد، وهنا المجموعة الأولية |
| `items/<type>/<id>.json` | عنصر واحد في كل ملف، وهذا اللي يكتبه الاستوديو. إذا له نفس المعرّف حق عنصر في حزمة، يحلّ مكانه |
| `assets/fonts`, `assets/sounds` | ملفات الخطوط والأصوات اللي تشير لها العناصر |
| `index.json` | فهرس خفيف للتطبيق. يتحدث تلقائياً من الاستوديو، أو بالإجراء `lib_index` |
| `exports/` | ملفات التصدير اللي تحفظها من الاستوديو |

## الأنواع (type)
`ad` قالب إعلان كامل · `scene` مشهد · `text_fx` حركة نص · `product_fx` حركة منتج · `transition` انتقال ·
`background` خلفية · `frame` إطار · `overlay` مؤثر بصري · `sound` مؤثر صوتي · `font` خط · `icon` أيقونة · `graphic` عنصر جرافيكي

## Contracts (for people writing code items)
- `scene`, `background`, `frame`, `overlay`: `code` receives `api` and may return `t => {}`.
  - `api.A` is the ad data (title, subtitle, hook, specs, price_text, old_price, end, cta, brand, url, labels).
  - Helpers: `api.text(node, text, {at})`, `api.product(node, {img, at})`, `api.on((t, lt) => …)`, `api.sfx(t, kind)`, `api.icon(id)`, `api.iconFor(text)`, `api.fit(node, max, min, chars)`.
  - `scene` also declares `roles`, a subset of hook, hero, specs, price, cta.
- `text_fx`: `(n, q, x, i, P, t)`, styles one word or line. `q` goes 0→1 while it enters; `x` goes 0→1 while it leaves.
- `product_fx`: `(n, q, lt, x, P, t, i)`, where `lt` is the seconds since the product appeared.
- `transition`: `(api, c, col)` returns `t => {}`. `c` is the cut time.
- `css`: write `.X` for "this item", and it is scoped automatically.
- `sound`: either `kind: "pack"` (punchy / soft / cinematic / retro), or `kind: "synth"` with `layers` (noise / sine / square / saw / tri, f0→f1, attack, decay, lp, hp, drive), or `kind: "file"` with `file`.
  - `replaces` swaps one built-in sound: whoosh, hit, hit_soft, pop, riser, ding, shimmer or tick.
- `ad`: names parts by id (`scenes.<role>.scene/text_fx/product_fx`, `bg`, `frame`, `overlays`, `transitions[4]`, `fonts.head/body`, `palette`, `sounds`, `music`).
  - A missing id is replaced automatically, so an ad never fails.
- `dark_only: true` keeps glowing parts off light backgrounds. `display_only: true` on a font means it is used for headings only.

The renderer runs every code item in a headless browser during the GitHub Action. Import packs only from sources you trust.

## Credits
- Icons: [Lucide](https://lucide.dev) (ISC).
- Fonts: Google Fonts via Fontsource (SIL Open Font License).
- Transitions and overlays: some are ported from HyperFrames ideas (Apache-2.0). See `NOTICE.md`.

## استوديو المصباح

اختر «استوديو المصباح» من إعدادات طريقة التركيب. يظهر رقم التصميم في تفاصيل الإعلان. لإعادة استخدامه اكتب الرقم بلا فواصل في نافذة إعادة إنشاء الإعلان. الرقم يثبت التكوين البصري في الإصدار الحالي للمكتبة. يظل النص والصوت والصور تابعين لبيانات الإعلان، وقد تتغير النتيجة عند تعطيل عنصر أو تعديل ملفه.

يولّد المحرك التصاميم عند الطلب من ٢٤٠ قالبًا، و١٠ معالجات بصرية، و٢٥ تسلسل انتقال، و٢٥ اقترانًا لحركات النص والمنتج. حاصل الضرب ١٬٥٠٠٬٠٠٠ تركيبة بالإعدادات الافتراضية. تتشارك التصاميم في عناصر، وقد تتشابه خصوصًا عند تعطيل الانتقالات أو حصر الألوان.

في «أفكار الإعلان» تُحفظ الجملة الافتتاحية وشرط توفر السعر أو المواصفات أو الخصم. اترك كلمات المنتج فارغة للفكرة العامة. إذا اخترت فكرة يدويًا لمنتج لا تنطبق عليه شروطها، يوضح المحرك السبب. يخزن سجل الوصفات آخر ١٢٠ اختيارًا، ويبدأ بإعادة الأقدم عند نفاد الأفكار المناسبة للمنتج.

تحتوي ملفات atlas-type على ٢٤ عائلة عربية إضافية. أسماء المصادر والتراخيص في [دليل الخطوط](assets/fonts/ATLAS.md).

# خطة النقل الكاملة: من كتالوج tracehound إلى TRACE

الأرقام دي كلها محسوبة من `sites.json` بتاعنا (119 موقع نشط) ومن مخرجات السكربت
`scripts/convert_site_definitions.py`، مش تقديرات.

| البند | العدد |
|---|---|
| مواقع نشطة في الكتالوج | 119 |
| منها بتكلّم JSON API | 54 |
| منها بتقرا صفحة HTML | 65 |
| مواقع معزولة عندنا (مش داخلة الحساب) | 2 |

## المرحلة 1 — جاهزين للتحميل الآن (21 موقع)

اتحوّلوا لقواعد TRACE، وكل التلات حقول اللي الـPlatform بيطلبها (رابط السياسة، ملاحظة
السياسة، ملاحظة الحدود) متسجّلة من صفحة رسمية، فالمحرّك بيحمّلهم فعلاً.

- Mixcloud
- Bitbucket
- Codeberg
- GitLab
- RubyGems
- crates.io
- Chess.com
- Ask Different
- Ask Ubuntu
- Chemistry
- English Language
- Gaming Q&A
- Mathematics
- Photography
- Physics
- Server Fault
- Stack Overflow
- Super User
- Travel
- Unix & Linux
- Wikipedia

الخطوة: تشغيل الـself-check على كل واحد (يوزرنيم موجود + يوزرنيم مستحيل) قبل ما يتفعّل.

## المرحلة 2 — محوّلين وناقصهم تلات حقول (9 موقع)

قواعدهم اتحوّلت صح، بس مفيش صفحة رسمية اتقريت ليهم، فالحقول فاضية والمحرّك بيرفضهم
لحد ما حد يجيب المصدر.

- Anaconda
- Codeforces
- Gitee
- Hex.pm
- Keybase
- Launchpad
- Scratch
- npm
- Duolingo

الجهد: صفحة واحدة لكل موقع، 5 دقايق للموقع.

## المرحلة 3 — مرفوضين لأن شروطهم بتمنع الوصول الآلي (2)

- LeetCode
- Dailymotion

التوصية: يتشالوا من الكتالوج خالص بدل ما نتحوّل لموقع بنخالف شروطه.

## المرحلة 4 — محتاجين capture حقيقي (2)

- Medium
- Packagist

قاعدتهم بتقرا الحالة بس (200/404). محتاجين تسجيل واحد بيوزرنيم موجود وواحد مستحيل
يثبت إن الحالة بتفرّق، وبعدها يتحوّلوا لـ`html_status`.

## المرحلة 5 — قواعد API مرفوضة، كل واحدة محتاجة قاعدة جديدة (20)

**قاعدتهم "أي 200 = موجود" (16):** مفيش حقل نطابقه، ودي الحالة اللي شلناها من
محرّكنا بعد Steam وHashnode.

- Codewars
- DEV Community
- Docker Hub
- Gravatar
- Minecraft
- Lichess
- Bitwarden Community
- Discourse Meta
- Let's Encrypt Community
- Obsidian Forum
- OpenAI Community
- Python Community
- Rust Users
- n8n Community
- Mastodon
- Kick

**عندهم `not_found_status` بس (3):** بيقولوا إيه اللي يعني "مش موجود" ومش
بيقولوا إيه اللي يعني "موجود".

- Bluesky
- Pixelfed
- TikTok

**القاعدة بتختبر الجسم كله (1):** مفيش حقل.

- Hacker News

## المرحلة 6 — مواقع HTML (65 موقع)

مفيش ليهم أي قاعدة API، فكل واحد محتاج collector بيقرا الصفحة: إما نص مميز (7 مواقع)
أو حالة مع capture (58 موقع). دي أكبر مرحلة وأطولها، وبتتعمل موقع موقع.

## الترتيب الموصى به

1. المرحلة 1: تشغيل الـself-check على الـ21 وتفعيل اللي بيعدّي.
2. المرحلة 2: تكميل المصادر للـ9 (أرخص مكسب: 9 موقع بصفحة لكل واحد).
3. المرحلة 3: شيل الـ2 من الكتالوج.
4. المرحلة 5: الـ3 اللي عندهم إشارة نفي واضحة (Bluesky, Pixelfed, TikTok) أسهل من الـ16 اللي مالهمش أي إشارة.
5. المرحلة 4: الـ['Medium', 'Packagist'] بعد ما يتسجّل الـcapture.
6. المرحلة 6: الـ65 موقع HTML، واحدة واحدة.

المجموع اللي بيوصل لمرحلة "شغّال ومتحقّق منه" من غير شغل جديد على المحرّك:
21 + 9 = 30 من 54 موقع API،
و65 موقع HTML لسه محتاجين شغل.

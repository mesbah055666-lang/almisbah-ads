"""Count distinct Salla details before merging the merchant's ad copy."""
import re

# Keep in sync with the uncompressed catalog fallback in shop.js.
PLACEHOLDER = {'جاهز', 'جاهزة', 'متوفر', 'متاح', 'نعم', 'لا', 'غيرمتوفر', 'لايوجد', 'بدون', 'ready', 'none', 'null', 'na'}
HINT = re.compile(r'شاشة|ذاكرة|تخزين|سعة|بطاري|معالج|كاميرا|دقة|وزن|مقاس|حجم|أبعاد|لون|خامة|قماش|مادة|منشأ|صنع|موديل|إصدار|نظام|شبكة|منفذ|شحن|قوة|واط|سرعة|مكونات|محتويات|عدد|طول|ارتفاع|النوع|الماركة|بلد|يدعم|تدعم|بلوتوث|ميكروفون|لاسلكي|مقاوم|مصنوع|اتصال|مزوّد|مزود|مجهز|تقنية|منافذ|طاقة|قدرة|جهد|مقبض|مؤشر|[0-9٠-٩]\s*(?:متر|سم|ساعة|بوصة|مل|لتر|جيجا|gb|mah|hz|w)', re.I)
NOISE = re.compile(r'توصيل|شحن مجاني|اطلب|تسوّق|تسوق الآن|خصم|ريال|للطلب|https?://|واتساب|السعر|اشتر الآن')


def key(text):
    return re.sub('[^a-z0-9ء-غف-ي٠-٩]', '', str(text or '').lower())


def count(product):
    desc = product.get('description') or ''
    if key(desc) in PLACEHOLDER:
        return 0
    details = set()
    def add(label, value):
        value = str(value or '').strip()
        v = key(value)
        if not v or v in PLACEHOLDER or NOISE.search(label + ' ' + value):
            return
        if label and key(label) not in ('الحالة', 'حالةالمنتج', 'التوفر', 'السعر', 'المخزون'):
            details.add(key(label) + v)
        elif not label and len(v) >= 5 and HINT.search(value):
            details.add(v)
    for item in product.get('store_specs', product.get('specs')) or []:
        add(item.get('label') or '', item.get('value'))
    for line in desc.splitlines():
        line = line.strip(' •*-–✓✔▪◆')
        pair = re.match(r'^([^:：|]{2,30})[:：|](.+)$', line)
        if pair:
            add(*pair.groups())
        elif not line.endswith(':'):
            add('', line)
    return len(details)

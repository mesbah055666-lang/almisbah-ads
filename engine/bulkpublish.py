"""BulkPublish Snapchat transport. Never expose the key or raw API responses."""
import os
import time
import requests
from engine import store

BASE = 'https://app.bulkpublish.com/api/'


def request(method, path, **kw):
    key = os.getenv('BULKPUBLISH_API_KEY', '').strip()
    if not key:
        raise RuntimeError('أضف BULKPUBLISH_API_KEY في أسرار GitHub Actions')
    try:
        r = requests.request(method, BASE + path, headers={'Authorization':'Bearer ' + key},
                             timeout=(10, 120), allow_redirects=False, **kw)
        if not 200 <= r.status_code < 300:
            reason = {401:'تحقق من المفتاح',403:'تحقق من صلاحية النشر وحدود الباقة',
                      400:'راجع صيغة الفيديو ومدته وحالة المنشور',429:'تجاوزت حد الطلبات'}.get(r.status_code,'تعذر إتمام الطلب')
            try:
                raw=r.json()
                error=raw.get('error')
                info=error if isinstance(error,dict) else raw
                code=info.get('code')
                reason={'QUOTA_EXCEEDED':'وصلت حد الباقة','FEATURE_DISABLED':'الميزة غير متاحة في الباقة',
                        'PLATFORM_DISABLED':'المنصة متوقفة','FORBIDDEN':'الصلاحيات غير كافية',
                        'APPROVAL_REQUIRED':'تحتاج موافقة داخل BulkPublish'}.get(code,reason)
                resource=info.get('resource')
                if resource in ('postsPerDay','postsPerMonth','apiRequestsPerDay','storage','postsToday'):
                    reason+=' · '+resource
            except (ValueError,AttributeError,TypeError):
                pass
            raise RuntimeError(f'BulkPublish ({r.status_code}) · {reason}')
        return r.json() if r.content else {}
    except (requests.RequestException, ValueError):
        raise RuntimeError('تعذر تأكيد استجابة BulkPublish. راجع حالة المنشور قبل إعادة المحاولة.') from None


def channels():
    data = request('GET','channels')
    caps = data.get('capabilities') or {}
    if any(caps.get(k) is False for k in ('canCreatePosts','canPublishPosts')):
        raise RuntimeError('مفتاح BulkPublish يحتاج صلاحية إنشاء المنشورات ونشرها')
    result = {str(c['id']):str(c.get('accountName') or c['id'])[:100]
              for c in data['channels'] if c.get('platform') == 'snapchat' and c.get('isActive')
              and not c.get('needsReconnect') and c.get('platformAvailable') is not False}
    if not result:
        raise RuntimeError('لم نجد قناة سناب نشطة. تحقق من الربط في BulkPublish')
    return result


def check(*_):
    st = store.state()
    try:
        st['bp_channels'] = channels()
        st.setdefault('connected',{}).setdefault('bulkpublish',store.now_iso())
        st.pop('bp_error',None)
    except Exception as e:
        st.setdefault('connected',{}).pop('bulkpublish',None)
        st['bp_channels'] = {}
        st['bp_error'] = str(e)[:180] if isinstance(e,RuntimeError) else 'تعذّر فحص القنوات'
        raise
    finally:
        st["bp_checked"] = store.now_iso()
        store.save_state(st)


def identifier(obj, field):
    value = (obj.get(field) or obj).get('id')
    if not str(value).isdigit():
        raise RuntimeError('لم يُرجع BulkPublish رقم الملف أو المنشور')
    return int(value)


def publish(video, caption, s, m):
    channel = str(s.get('bp_channel',''))
    known = store.state().get('bp_channels',{})
    if channel not in known or channels().get(channel) != known[channel]:
        raise RuntimeError('راجع قناة سناب المختارة وأعد فحص BulkPublish')
    target = s.get('snap_post','spotlight')
    kinds = ['story','spotlight'] if target == 'both' else [target]
    if not set(kinds) <= {'story','spotlight'}:
        raise ValueError('وجهة نشر غير صالحة')
    job = m.setdefault('bp_job',dict(channel=channel,target=target,posts={}))
    if job['channel'] != channel or job['target'] != target:
        raise RuntimeError('راجع المنشور السابق في BulkPublish قبل تغيير وجهته')
    posts = job['posts']
    if not job.get('media'):
        if os.path.getsize(video) > 100_000_000:
            raise RuntimeError('حجم الفيديو يتجاوز ١٠٠ ميجابايت')
        with open(video,'rb') as f:
            job['media'] = identifier(request('POST','media',files={'file':('ad.mp4',f,'video/mp4')}),'file')
        store.save_meta(m['id'],m)
    def refresh(item):
        data = request('GET','posts/' + str(int(item['id'])))
        status = (data.get('post') or data).get('status')
        item['status'] = status if status in ('published','failed','draft','processing','publishing') else 'unknown'
        store.save_meta(m['id'],m)

    for kind in kinds:
        fresh = kind not in posts
        if fresh:
            body = dict(content=caption[:160] if kind=='spotlight' else '', status='draft',
                        channels=[dict(channelId=int(channel),platform='snapchat')],
                        mediaFiles=[job['media']],postTypeOverrides={'snapchat':kind},
                        deleteMediaAfterPublish=False)
            pid = identifier(request('POST','posts',json=body),'post')
            posts[kind] = dict(id=pid,status='draft')
            store.save_meta(m['id'],m)
        item = posts[kind]
        if item['status']=='published':
            continue
        path = 'posts/' + str(int(item['id']))
        if not fresh:
            refresh(item)
        if item['status'] in ('draft','failed'):
            request('POST',path+'/publish',json={})
    # Limit status reads on small plans. A retry checks existing IDs first.
    for attempt, delay in enumerate((25, 50)):
        time.sleep(delay)
        for item in posts.values():
            if item['status']=='published':
                continue
            refresh(item)
        if all(i['status']=='published' for i in posts.values()):
            return {k+'_id':v['id'] for k,v in posts.items()} | {'provider':'bulkpublish'}
        if any(i['status']=='failed' for i in posts.values()) or attempt==1:
            raise RuntimeError('لم يتأكد نشر كل الوجهات. راجع BulkPublish ثم أعد المحاولة بنفس الوجهة للتحقق من المنشورات الحالية.')

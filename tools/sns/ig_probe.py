import sys,os,json
sys.path.insert(0,os.path.join(os.path.dirname(__file__),'..','post'))
import p_meta
tok=p_meta.page_token(); ig=p_meta.IG_USER_ID
def g(path,**q):
    q['access_token']=tok; return p_meta._call("GET",f"{p_meta.GRAPH}/{path}",q)
items=[]; after=None
for _ in range(8):
    q=dict(fields="id,timestamp,caption,media_type,media_product_type,is_shared_to_feed,like_count,comments_count",limit=50)
    if after: q['after']=after
    r=g(f"{ig}/media",**q); items+=r['data']; after=r.get('paging',{}).get('cursors',{}).get('after')
    if not after: break
for x in items:
    v={}
    for ms in ("views,reach,saved,shares,likes,comments,total_interactions,ig_reels_avg_watch_time,ig_reels_video_view_total_time,reels_skip_rate","views,reach,saved,shares,likes,ig_reels_avg_watch_time,ig_reels_video_view_total_time","views,reach,saved,shares"):
        try:
            d=g(f"{x['id']}/insights",metric=ms); v={y['name']:(y.get('values') or [{}])[0].get('value') for y in d['data']}; break
        except Exception as e: v={'err':str(e)[:60]}
    print(json.dumps({'t':x['timestamp'][:16],'ty':x.get('media_product_type'),'feed':x.get('is_shared_to_feed'),'cap':(x.get('caption') or '')[:90].replace('\n',' | '),**v},ensure_ascii=False))
try:
    for br in ("country","age","gender"):
        d=g(f"{ig}/insights",metric="follower_demographics",period="lifetime",metric_type="total_value",breakdown=br)
        print(json.dumps({'demo':br,'d':d['data'][0]['total_value']['breakdowns'][0]['results'][:25]},ensure_ascii=False))
except Exception as e: print(json.dumps({'demo_err':str(e)[:200]}))

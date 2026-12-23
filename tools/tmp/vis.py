import urllib.request
UA="facebookexternalhit/1.1"
for u in ["100347286253225","100347286253225/","100347286253225/videos/","profile.php?id=100347286253225","100347286253225/about/","hsuzukidrums"]:
    try:
        with urllib.request.urlopen(urllib.request.Request("https://www.facebook.com/"+u,headers={"User-Agent":UA,"Accept-Language":"ja"}),timeout=30) as r:
            t=r.read().decode("utf-8","replace"); print("RES",u,r.status,"og" if 'property="og:title"' in t else "noog",len(t))
    except Exception as e: print("RES",u,type(e).__name__,getattr(e,"code",""))

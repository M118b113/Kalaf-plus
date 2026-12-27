#!/usr/bin/env python3
"""ConfigsHUB: collect VLESS/VMess, country-filter, TCP and real Xray checks."""
import base64, concurrent.futures, ipaddress, json, os, re, shutil, socket, subprocess
import tempfile, time, urllib.parse, urllib.request, uuid
from html.parser import HTMLParser
from datetime import datetime, timezone
from pathlib import Path

OUT=Path("sub"); OUT.mkdir(exist_ok=True)
TG_SOURCES=["persianvpnhub","getthiskeynow","Outline_ir","SimChin_ir","kalafbooster"]
UNTESTED_TG_SOURCES={"kalafbooster"}
SOURCES=[
 "https://raw.githubusercontent.com/mehrtat/vless-collector/main/sub.txt",
 "https://raw.githubusercontent.com/MahanKenway/Freedom-V2Ray/main/configs/vmess.txt",
 "https://raw.githubusercontent.com/MahanKenway/Freedom-V2Ray/main/configs/mix.txt"]
FLAGS={"DE":"🇩🇪"}
PAGES=int(os.getenv("MAX_TELEGRAM_PAGES","50")); WORKERS=int(os.getenv("TCP_WORKERS","100"))
TCP_TIMEOUT=float(os.getenv("TCP_TIMEOUT","4")); TESTS=int(os.getenv("XRAY_TESTS","5"))
MIN_OK=int(os.getenv("XRAY_MIN_SUCCESSES","3")); XRAY_TIMEOUT=float(os.getenv("XRAY_TIMEOUT","8"))
XRAY=shutil.which("xray"); CURL=shutil.which("curl")
TEST_URL="https://www.instagram.com/"
ACCEPTED_HTTP={"200","204","301","302"}

def fetch(url,timeout=18,retries=3):
 last=None
 for attempt in range(retries):
  try:
   req=urllib.request.Request(url,headers={"User-Agent":"Mozilla/5.0 (compatible; ConfigsHUB/1.0; +https://github.com/M118b113/Kalaf-plus)"})
   with urllib.request.urlopen(req,timeout=timeout) as r: return r.read().decode("utf-8","replace")
  except Exception as e:
   last=e
   if attempt+1<retries: time.sleep(2**attempt)
 raise last

def decode_sub(s):
 s=s.strip()
 if re.search(r"(?i)(vless|vmess)://",s): return s
 try: return base64.b64decode(re.sub(r"\s+","",s)+"="*(-len(re.sub(r"\s+","",s))%4)).decode("utf-8","replace")
 except Exception: return s

class TelegramPostParser(HTMLParser):
 # HTML void elements never have a matching end tag. Telegram emits several
 # of them (especially <br/>); decrementing text_depth for those tags used to
 # close the message-text container early and silently drop all config URIs.
 VOID_ELEMENTS={"area","base","br","col","embed","hr","img","input","link","meta","param","source","track","wbr"}
 def __init__(self,channel="persianvpnhub"):
  super().__init__(convert_charrefs=True)
  self.channel=channel
  self.posts=[]; self.current=None; self.text_depth=0
 def handle_starttag(self,tag,attrs):
  a=dict(attrs); classes=a.get("class","").split()
  if tag=="div" and "tgme_widget_message" in classes and a.get("data-post","").casefold().startswith(self.channel.casefold()+"/"):
   if self.current is not None: self.posts.append(self.current)
   self.current={"id":int(a["data-post"].rsplit("/",1)[1]),"parts":[]}
  if self.current is None: return
  if self.text_depth:
   if tag not in self.VOID_ELEMENTS: self.text_depth+=1
   href=a.get("href","")
   if href.lower().startswith(("vless://","vmess://")): self.current["parts"].append(href)
  elif tag=="div" and "tgme_widget_message_text" in classes:
   self.text_depth=1
   href=a.get("href","")
   if href.lower().startswith(("vless://","vmess://")): self.current["parts"].append(href)
 def handle_startendtag(self,tag,attrs):
  # HTMLParser normally calls handle_endtag after handle_starttag for <x/>.
  # Void elements have no matching end tag, so process only their start.
  self.handle_starttag(tag,attrs)
  if tag not in self.VOID_ELEMENTS:
   self.handle_endtag(tag)
 def handle_endtag(self,tag):
  if tag in self.VOID_ELEMENTS: return
  if self.text_depth:
   self.text_depth-=1
   if self.text_depth==0 and self.current is not None:
    self.current["parts"].append("\\n")
 def handle_data(self,data):
  if self.text_depth and self.current is not None: self.current["parts"].append(data)
 def close(self):
  super().close()
  if self.current is not None:
   self.posts.append(self.current); self.current=None

# Rolling window: every run starts at the newest public page and walks backward at most PAGES pages.
# This intentionally re-reads the latest window; pages that fall beyond it are excluded next run.
def telegram(channel="persianvpnhub"):
 out=[]; errs=[]; seen=set(); before=None; page_stats=[]; previous_min=None
 for i in range(PAGES):
  url=f"https://t.me/s/{channel.lower()}"+(f"?before={before}" if before is not None else "")
  try:
   page=fetch(url)
   parser=TelegramPostParser(channel); parser.feed(page); parser.close()
  except Exception as e:
   errs.append(f"telegram page {i+1}: {type(e).__name__}: {e}"); break
  posts=parser.posts
  ids=[p["id"] for p in posts]
  if not ids:
   page_stats.append({"page":i+1,"before":before,"posts":0,"links":0,"stop":"no_public_posts"})
   break
  page_links=0
  for post in posts:
   text="".join(post["parts"])
   candidates=[text]  # parts are already concatenated; scan each post only once
   for part in candidates:
    for match in re.findall(r"(?i)(?:vless|vmess)://[^\s<>\"']+",part):
     uri=urllib.parse.unquote(match.strip().strip("`'\\\"<>()[]{}.,;"))
     if not re.match(r"(?i)^(vless|vmess)://",uri): continue
     if "pages.dev" in uri.lower() or "workers.dev" in uri.lower(): continue
     key=uri.split("#",1)[0]
     if key not in seen:
      seen.add(key); out.append(uri); page_links+=1
  page_min=min(ids)
  page_stats.append({"page":i+1,"before":before,"posts":len(posts),"min_post_id":page_min,"max_post_id":max(ids),"unique_links":page_links})
  if previous_min is not None and page_min>=previous_min:
   errs.append(f"telegram pagination did not move backwards on page {i+1}: {page_min} >= {previous_min}")
   break
  previous_min=page_min
  if before==page_min: break
  before=page_min
 stats={"channel":channel,"pages_fetched":len(page_stats),"posts_seen":sum(x["posts"] for x in page_stats),"unique_links":len(out),"vless_links":sum(x.lower().startswith("vless://") for x in out),"vmess_links":sum(x.lower().startswith("vmess://") for x in out),"page_limit":PAGES,"page_details":page_stats}
 if len(page_stats)>=PAGES: stats["page_limit_reached"]=True
 return out,errs,stats

def clean_uri(s):
 s=s.strip().strip("`'\"<>()[]{}.,;")
 if not re.match(r"(?i)^(vless|vmess)://",s): return None
 if "pages.dev" in s.lower() or "workers.dev" in s.lower(): return None
 return s

def parse_vless(uri):
 p=urllib.parse.urlsplit(uri); q=urllib.parse.parse_qs(p.query)
 host=p.hostname; port=p.port
 if not host or not port or not p.username: raise ValueError("invalid VLESS URI")
 net=q.get("type",["tcp"])[0]; sec=q.get("security",["none"])[0]
 stream={"network":net}
 if sec=="tls":
  stream.update(security="tls",tlsSettings={"serverName":q.get("sni",[host])[0],"fingerprint":q.get("fp",["chrome"])[0]})
 elif sec=="reality":
  stream.update(security="reality",realitySettings={"serverName":q.get("sni",[host])[0],"fingerprint":q.get("fp",["chrome"])[0],"publicKey":q.get("pbk",[""])[0],"shortId":q.get("sid",[""])[0],"spiderX":q.get("spx",["/"])[0]})
 if net=="ws": stream["wsSettings"]={"path":q.get("path",["/"])[0],"headers":{"Host":q.get("host",[host])[0]}}
 elif net=="grpc": stream["grpcSettings"]={"serviceName":q.get("serviceName",q.get("service_name",[""]))[0]}
 elif net=="httpupgrade": stream["httpupgradeSettings"]={"path":q.get("path",["/"])[0],"host":q.get("host",[host])[0]}
 settings={"address":host,"port":port,"id":p.username,"encryption":q.get("encryption",["none"])[0]}
 flow=q.get("flow",[""])[0]
 if flow: settings["flow"]=flow
 if sec=="reality":
  public_key=q.get("pbk",q.get("password",[""]))[0]
  if public_key: stream["realitySettings"]["password"]=public_key
  stream["realitySettings"].pop("publicKey",None)
 outbound={"protocol":"vless","settings":settings,"streamSettings":stream}
 return host,port,outbound

def parse_vmess(uri):
 raw=uri.split("://",1)[1].split("#",1)[0]; raw += "="*(-len(raw)%4)
 o=json.loads(base64.b64decode(raw)); host=o.get("add"); port=int(o.get("port",0))
 if not host or not port: raise ValueError("invalid VMess host/port")
 net=o.get("net","tcp"); stream={"network":net}
 if o.get("tls"):
  stream.update(security="tls",tlsSettings={"serverName":o.get("sni") or o.get("host") or host})
 if net=="ws": stream["wsSettings"]={"path":o.get("path","/"),"headers":{"Host":o.get("host",host)}}
 elif net=="grpc": stream["grpcSettings"]={"serviceName":o.get("path","")}
 outbound={"protocol":"vmess","settings":{"address":host,"port":port,"id":o.get("id"),"security":o.get("scy","auto")},"streamSettings":stream}
 return host,port,outbound

def parse(uri):
 proto=uri.split(":",1)[0].lower()
 host,port,out=(parse_vless(uri) if proto=="vless" else parse_vmess(uri))
 return {"uri":uri,"protocol":proto,"host":host,"port":port,"outbound":out,"id":uuid.uuid5(uuid.NAMESPACE_URL,uri.split("#",1)[0]).hex}

def dedupe_nodes(nodes, use_resolved_ip=False):
 # Compare the effective Xray outbound, not the source URI text. Remarks,
 # query ordering, and URI parameters ignored by Xray therefore cannot create
 # duplicate published entries. When TCP resolution is known, compare the
 # vetted destination IP because real_test() routes Xray to that exact IP.
 unique=[]; seen=set(); duplicates=0
 for node in nodes:
  outbound=json.loads(json.dumps(node["outbound"]))
  if use_resolved_ip and node.get("ip"):
   outbound["settings"]["address"]=node["ip"]
  key=json.dumps(outbound,sort_keys=True,separators=(",",":"),ensure_ascii=False)
  if key in seen:
   duplicates+=1
   continue
  seen.add(key); unique.append(node)
 return unique,duplicates

def split_untested_nodes(nodes, untested_ids):
 # Nodes from explicitly bypassed sources skip TCP, GeoIP, and Xray checks.
 bypassed=[n for n in nodes if n["id"] in untested_ids]
 checked=[n for n in nodes if n["id"] not in untested_ids]
 return checked,bypassed

def merge_final_nodes(accepted, untested):
 # Keep checked/accepted entries first so they win when a bypassed entry is
 # semantically identical. Different effective Xray outbounds remain distinct.
 return dedupe_nodes(list(accepted)+list(untested))

def is_public_ip(value):
 try:
  return ipaddress.ip_address(value).is_global
 except ValueError:
  return False

def tcp(node):
 t=time.perf_counter()
 try:
  # Resolve once, reject non-global destinations, and connect to the vetted IP
  # to reduce SSRF and DNS-rebinding exposure in the collector runner.
  infos=socket.getaddrinfo(node["host"],node["port"],type=socket.SOCK_STREAM)
  addresses=list(dict.fromkeys(info[4][0] for info in infos))
  public=[ip for ip in addresses if is_public_ip(ip)]
  if not public:
   raise ValueError("host resolves only to non-public IP addresses")
  node["ip"]=public[0]
  node["resolved_ips"]=public
  with socket.create_connection((node["ip"],node["port"]),timeout=TCP_TIMEOUT):
   node["tcp_ok"]=True
   node["tcp_ms"]=round((time.perf_counter()-t)*1000,2)
 except Exception as e:
  node["tcp_ok"]=False
  node["tcp_ms"]=None
  node["tcp_error"]=f"{type(e).__name__}: {e}"
 return node

def geo(ips):
 result={}
 errors=[]
 # Primary: Country.is supports unauthenticated POST batches of up to 100 IPs.
 # Fallback: ip-api batch for any IPs missing from the primary response.
 for i in range(0,len(ips),100):
  batch=ips[i:i+100]
  unresolved=list(batch)
  last_error=None
  for attempt in range(3):
   try:
    data=json.dumps(batch).encode()
    req=urllib.request.Request(
     "https://api.country.is/",
     data=data,
     headers={"Content-Type":"application/json","Accept":"application/json","User-Agent":"ConfigsHUB/1.2"},
     method="POST")
    with urllib.request.urlopen(req,timeout=18) as response:
     rows=json.loads(response.read())
    if not isinstance(rows,list):
     raise ValueError(f"unexpected Country.is response shape for batch {i//100+1}")
    seen=set()
    for item in rows:
     ip=item.get("ip")
     country=item.get("country")
     if ip in batch and country:
      result[ip]=country
      seen.add(ip)
    unresolved=[ip for ip in batch if ip not in seen]
    last_error=None
    break
   except Exception as exc:
    last_error=f"{type(exc).__name__}: {exc}"
    if attempt<2: time.sleep(2**attempt)
  if last_error:
   errors.append({"batch":i//100+1,"provider":"country.is","ips":len(batch),"error":last_error})
  # Retry only unresolved addresses with the previous provider.
  if unresolved:
   fallback_error=None
   for attempt in range(2):
    try:
     data=json.dumps([{"query":ip,"fields":"status,message,countryCode,query"} for ip in unresolved]).encode()
     req=urllib.request.Request(
      "http://ip-api.com/batch",data=data,
      headers={"Content-Type":"application/json","User-Agent":"ConfigsHUB/1.2"})
     with urllib.request.urlopen(req,timeout=20) as response:
      rows=json.loads(response.read())
     if not isinstance(rows,list):
      raise ValueError(f"unexpected ip-api response shape for batch {i//100+1}")
     seen=set()
     for item in rows:
      ip=item.get("query")
      if item.get("status")=="success" and item.get("countryCode"):
       result[ip]=item["countryCode"]
       seen.add(ip)
     unresolved=[ip for ip in unresolved if ip not in seen]
     fallback_error=None
     break
    except Exception as exc:
     fallback_error=f"{type(exc).__name__}: {exc}"
     if attempt==0: time.sleep(1)
   if fallback_error:
    errors.append({"batch":i//100+1,"provider":"ip-api-fallback","ips":len(unresolved),"error":fallback_error})
   if unresolved and not fallback_error:
    errors.append({"batch":i//100+1,"provider":"both","ips":len(unresolved),"error":"No country returned for unresolved IPs"})
 return result,errors

def free_port():
 with socket.socket() as s: s.bind(("127.0.0.1",0)); return s.getsockname()[1]

def country_test_policy(country):
 return {"attempts":TESTS,"minimum_successes":MIN_OK}

def real_test(n):
 policy=country_test_policy(n.get("country"))
 attempts=policy["attempts"]; minimum=policy["minimum_successes"]
 tests=[]
 if not XRAY or not CURL:
  n.update(xray_tests=[],xray_successes=0,xray_ok=False,xray_attempts_required=attempts,xray_attempts_completed=0,xray_minimum_successes=minimum,xray_error="xray/curl missing"); return n
 port=free_port()
 outbound=json.loads(json.dumps(n["outbound"]))
 # Keep the URI hostname for TLS/Reality SNI, but route to the already-vetted IP.
 outbound["settings"]["address"]=n.get("ip") or n["host"]
 cfg={"log":{"loglevel":"warning"},"inbounds":[{"listen":"127.0.0.1","port":port,"protocol":"socks","settings":{"auth":"noauth","udp":False}}],"outbounds":[outbound,{"protocol":"freedom","tag":"direct"}]}
 with tempfile.TemporaryDirectory() as td:
  path=Path(td)/"config.json"; path.write_text(json.dumps(cfg))
  log_path=Path(td)/"xray.log"
  proc=None
  try:
   with log_path.open("w+",encoding="utf-8") as xlog:
    # Start Xray once per node and reuse the local SOCKS listener for all
    # independent Instagram probes. This removes repeated process startup
    # overhead without reducing the configured number of checks.
    proc=subprocess.Popen([XRAY,"run","-c",str(path)],stdout=xlog,stderr=subprocess.STDOUT)
    ready=False; deadline=time.time()+3
    while time.time()<deadline and proc.poll() is None:
     try:
      with socket.create_connection(("127.0.0.1",port),timeout=.15): ready=True; break
     except OSError: time.sleep(.08)
    if not ready:
     xlog.flush(); xlog.seek(0); xerr=xlog.read()[-2400:]
     failure=xerr or "SOCKS listener did not become ready"
     tests=[{"attempt":i,"ok":False,"error":failure,"xray_exit_code":proc.poll()} for i in range(1,attempts+1)]
    else:
     def request(url):
      started=time.perf_counter()
      try:
       result=subprocess.run([CURL,"-sS","-L","-o","/dev/null","-w","%{http_code}","--connect-timeout","4","--max-time",str(XRAY_TIMEOUT),"--socks5-hostname",f"127.0.0.1:{port}",url],capture_output=True,text=True,timeout=XRAY_TIMEOUT+2)
       elapsed=round((time.perf_counter()-started)*1000,2)
       status=result.stdout.strip()
       return {"ok":result.returncode==0 and status in ACCEPTED_HTTP,"http_status":status or None,"elapsed_ms":elapsed,"curl_exit_code":result.returncode,"curl_stderr":result.stderr.strip()[:800] or None}
      except Exception as exc:
       return {"ok":False,"elapsed_ms":round((time.perf_counter()-started)*1000,2),"error":f"{type(exc).__name__}: {exc}"}
     for attempt in range(1,attempts+1):
      instagram=request(TEST_URL)
      tests.append({"attempt":attempt,"ok":instagram["ok"],"elapsed_ms":instagram["elapsed_ms"],"http_status":instagram.get("http_status"),"target":"instagram_homepage","instagram":instagram})
     xlog.flush(); xlog.seek(0); xerr=xlog.read()[-1200:]
     if xerr:
      for item in tests: item["xray_log"]=xerr
  except Exception as e:
   tests=[{"attempt":i,"ok":False,"error":f"{type(e).__name__}: {e}"} for i in range(1,attempts+1)]
  finally:
   if proc and proc.poll() is None:
    proc.terminate()
    try: proc.wait(timeout=1)
    except subprocess.TimeoutExpired: proc.kill()
 good=[x for x in tests if x["ok"]]
 n.update(xray_tests=tests,xray_successes=len(good),xray_attempts_required=attempts,xray_attempts_completed=len(tests),xray_minimum_successes=minimum,xray_ok=len(good)>=minimum,xray_avg_ms=round(sum(x.get("elapsed_ms",0) for x in good)/len(good),2) if good else None,xray_reused_process=True)
 return n

def flag_link(uri,flag): return uri.split("#",1)[0]+"#"+urllib.parse.quote(flag,safe="")

def write_sub(name,links):
 # Keep complete VLESS/VMess URIs only; remove literal escaped line endings
 # and surrounding quotes that can leak in from Telegram post formatting.
 cleaned=[]; seen=set()
 for link in links:
  for candidate in re.split(r"[\r\n]+",str(link)):
   candidate=candidate.strip()
   while candidate.endswith("\\n") or candidate.endswith("\\r"): candidate=candidate[:-2].rstrip()
   candidate=candidate.strip().strip(chr(96)).strip(chr(34)+chr(39)+"<>()[]{}.,;")
   if not re.match(r"(?i)^(vless|vmess)://",candidate): continue
   key=candidate.split("#",1)[0]
   if key in seen: continue
   seen.add(key); cleaned.append(candidate)
 plain="\n".join(cleaned)+("\n" if cleaned else "")
 (OUT/f"{name}-plain.txt").write_text(plain)
 (OUT/f"{name}.txt").write_text(base64.b64encode(plain.encode()).decode())


def main():
 started=time.time(); errors=[]; raw=[]; bypass_raw=[]
 telegram_stats={}
 for channel in TG_SOURCES:
  telegram_links,telegram_errors,channel_stats=telegram(channel)
  raw+=telegram_links; errors+=telegram_errors
  if channel in UNTESTED_TG_SOURCES: bypass_raw+=telegram_links
  telegram_stats[channel]=channel_stats
  if channel_stats["posts_seen"]==0:
   errors.append(f"telegram source @{channel}: no public posts were parsed; check that the username is a public channel")
 for url in SOURCES:
  try: raw+=decode_sub(fetch(url)).splitlines()
  except Exception as ex: errors.append(f"{url}: {type(ex).__name__}: {ex}")
 unique=[]; seen=set(); dup=0
 for line in raw:
  u=clean_uri(line)
  if not u: continue
  key=u.split("#",1)[0]
  if key in seen: dup+=1; continue
  seen.add(key); unique.append(u)
 bypass_ids=set()
 for line in bypass_raw:
  u=clean_uri(line)
  if not u: continue
  try: bypass_ids.add(parse(u)["id"])
  except Exception: pass
 all_nodes=[]; unsupported=[]
 for u in unique:
  try: all_nodes.append(parse(u))
  except Exception as e: unsupported.append({"uri":u[:180],"error":f"{type(e).__name__}: {e}"})
 parsed_count=len(all_nodes)
 nodes,bypass_nodes=split_untested_nodes(all_nodes,bypass_ids)
 with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as pool: nodes=list(pool.map(tcp,nodes))
 nodes,semantic_duplicates=dedupe_nodes(nodes,use_resolved_ip=True)
 all_unique_nodes,all_unique_semantic_duplicates=dedupe_nodes(nodes+bypass_nodes)
 ipmap={n["ip"]:1 for n in nodes if n.get("tcp_ok") and n.get("ip")}
 geos,geo_errors=geo(list(ipmap))
 for n in nodes:
  n["country"]=geos.get(n.get("ip")); n["flag"]=FLAGS.get(n.get("country"))
 candidates=[n for n in nodes if n["tcp_ok"] and n["country"] in FLAGS]
 with concurrent.futures.ThreadPoolExecutor(max_workers=min(16,max(1,len(candidates)))) as pool: tested=list(pool.map(real_test,candidates))
 accepted=[n for n in tested if n.get("xray_ok")]
 final_nodes,final_semantic_duplicates=merge_final_nodes(accepted,bypass_nodes)
 accepted_ids={n["id"] for n in accepted}
 final_ids={n["id"] for n in final_nodes}
 bypass_node_ids={n["id"] for n in bypass_nodes}
 final_links=[]
 for n in final_nodes:
  final_links.append(flag_link(n["uri"],n.get("flag")) if n["id"] in accepted_ids else n["uri"])
 by={"vless":[],"vmess":[]}
 for n in sorted(accepted,key=lambda x:x.get("xray_avg_ms") or 10**9): by[n["protocol"]].append(flag_link(n["uri"],n["flag"]))
 write_sub("vless-all",by["vless"]); write_sub("vmess-all",by["vmess"]); write_sub("mix-all",final_links)
 # All parsed, semantically unique VLESS/VMess configs, including bypassed-source entries.
 write_sub("all-unique",[n["uri"] for n in all_unique_nodes])
 under=[n for n in accepted if n["protocol"]=="vless" and n.get("xray_avg_ms") is not None and n["xray_avg_ms"]<300]
 write_sub("vless-under-300ms",[flag_link(n["uri"],n["flag"]) for n in sorted(under,key=lambda x:x["xray_avg_ms"])])
 country_stats={}
 # Remove obsolete country-specific subscription files.
 for cc in ("tr","nl"):
  for proto in ("vless","vmess"):
   for suffix in (".txt","-plain.txt"):
    (OUT/f"{proto}-{cc}{suffix}").unlink(missing_ok=True)
 for cc,flag in FLAGS.items():
  country_stats[cc]={}
  for proto in ("vless","vmess"):
   selected=[n for n in accepted if n["country"]==cc and n["protocol"]==proto]
   country_stats[cc][proto]=len(selected)
   write_sub(f"{proto}-{cc.lower()}",[flag_link(n["uri"],flag) for n in selected])
 (OUT/"unsupported.json").write_text(json.dumps(unsupported,ensure_ascii=False,indent=2))
 details=[]
 for n in nodes+bypass_nodes:
  is_bypassed=n["id"] in bypass_node_ids
  reason=("source bypass: appended without TCP/GeoIP/Xray checks" if is_bypassed else "accepted" if n["id"] in accepted_ids else "TCP failed" if not n["tcp_ok"] else "country not allowed/unknown" if n.get("country") not in FLAGS else f"fewer than {n.get('xray_minimum_successes',MIN_OK)}/{n.get('xray_attempts_required',TESTS)} Xray checks")
  details.append({k:n.get(k) for k in ("id","protocol","host","port","ip","country","tcp_ok","tcp_ms","tcp_error","xray_successes","xray_avg_ms","xray_tests")} | {"accepted":n["id"] in accepted_ids,"tested":not is_bypassed,"included_in_final":n["id"] in final_ids,"source_bypassed":is_bypassed,"reason":reason})
 successful=[n["xray_avg_ms"] for n in accepted if n.get("xray_avg_ms") is not None]
 report={"generated_at":datetime.now(timezone.utc).isoformat(),"duration_seconds":round(time.time()-started,2),"schedule":"17 */3 * * * UTC","test_target":TEST_URL,"sources":[f"https://t.me/s/{channel}" for channel in TG_SOURCES]+SOURCES,"source_stats":{"telegram":telegram_stats},"telegram_window":{"mode":"latest_pages_rolling","max_pages_per_channel":PAGES,"restarts_from_latest_each_run":True,"older_pages_outside_window_excluded":True},"policy":{"countries":list(FLAGS),"default_xray_attempts":TESTS,"default_minimum_successes":MIN_OK,"country_overrides":{},"under_300ms_exclusive":True,"untested_telegram_sources":sorted(UNTESTED_TG_SOURCES)},"totals":{"raw_lines":len(raw),"unique_links":len(unique),"duplicates":dup,"parsed":parsed_count,"unique_configs":len(all_unique_nodes),"all_unique_subscription":len(all_unique_nodes),"semantic_duplicates":semantic_duplicates+all_unique_semantic_duplicates,"tcp_success":sum(n["tcp_ok"] for n in nodes),"country_candidates":len(candidates),"xray_tested":len(tested),"accepted":len(accepted),"unverified_source_configs":len(bypass_nodes),"unverified_added_to_final":sum(1 for n in final_nodes if n["id"] not in accepted_ids),"final_subscription":len(final_nodes),"final_subscription_semantic_duplicates":final_semantic_duplicates,"vless":len(by["vless"]),"vmess":len(by["vmess"]),"vless_under_300ms":len(under),"unsupported":len(unsupported)},"country_stats":country_stats,"latency_ms":{"mean_of_node_means":round(sum(successful)/len(successful),2) if successful else None,"min":min(successful) if successful else None,"max":max(successful) if successful else None},"errors":errors,"geo_errors":geo_errors,"nodes":details}
 (OUT/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
 print(json.dumps(report["totals"]))
 # Never report a healthy-looking empty run when GeoIP failed for every public IP.
 if ipmap and not geos:
  raise SystemExit("GeoIP lookup failed for every candidate IP; see sub/report.json geo_errors.")
if __name__=="__main__": main()
, "", candidate).strip()
   candidate=candidate.strip("`'\\"<>()[]{}.,;")
   if not re.match(r"(?i)^(vless|vmess)://",candidate): continue
   key=candidate.split("#",1)[0]
   if key in seen: continue
   seen.add(key); cleaned.append(candidate)
 plain="\\n".join(cleaned)+("\\n" if cleaned else "")
 (OUT/f"{name}-plain.txt").write_text(plain)
 (OUT/f"{name}.txt").write_text(base64.b64encode(plain.encode()).decode())

def main():
 started=time.time(); errors=[]; raw=[]
 telegram_stats={}
 for channel in TG_SOURCES:
  telegram_links,telegram_errors,channel_stats=telegram(channel)
  raw+=telegram_links; errors+=telegram_errors
  telegram_stats[channel]=channel_stats
  if channel_stats["posts_seen"]==0:
   errors.append(f"telegram source @{channel}: no public posts were parsed; check that the username is a public channel")
 for url in SOURCES:
  try: raw+=decode_sub(fetch(url)).splitlines()
  except Exception as ex: errors.append(f"{url}: {type(ex).__name__}: {ex}")
 unique=[]; seen=set(); dup=0
 for line in raw:
  u=clean_uri(line)
  if not u: continue
  key=u.split("#",1)[0]
  if key in seen: dup+=1; continue
  seen.add(key); unique.append(u)
 nodes=[]; unsupported=[]
 for u in unique:
  try: nodes.append(parse(u))
  except Exception as e: unsupported.append({"uri":u[:180],"error":f"{type(e).__name__}: {e}"})
 parsed_count=len(nodes)
 with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as pool: nodes=list(pool.map(tcp,nodes))
 nodes,semantic_duplicates=dedupe_nodes(nodes,use_resolved_ip=True)
 ipmap={n["ip"]:1 for n in nodes if n.get("tcp_ok") and n.get("ip")}
 geos,geo_errors=geo(list(ipmap))
 for n in nodes:
  n["country"]=geos.get(n.get("ip")); n["flag"]=FLAGS.get(n.get("country"))
 candidates=[n for n in nodes if n["tcp_ok"] and n["country"] in FLAGS]
 with concurrent.futures.ThreadPoolExecutor(max_workers=min(16,max(1,len(candidates)))) as pool: tested=list(pool.map(real_test,candidates))
 accepted=[n for n in tested if n.get("xray_ok")]
 by={"vless":[],"vmess":[]}
 for n in sorted(accepted,key=lambda x:x.get("xray_avg_ms") or 10**9): by[n["protocol"]].append(flag_link(n["uri"],n["flag"]))
 write_sub("vless-all",by["vless"]); write_sub("vmess-all",by["vmess"]); write_sub("mix-all",by["vless"]+by["vmess"])
 # All collected, semantically unique VLESS/VMess configs, regardless of TCP/Xray/country acceptance.
 write_sub("all-unique",[n["uri"] for n in nodes])
 under=[n for n in accepted if n["protocol"]=="vless" and n.get("xray_avg_ms") is not None and n["xray_avg_ms"]<300]
 write_sub("vless-under-300ms",[flag_link(n["uri"],n["flag"]) for n in sorted(under,key=lambda x:x["xray_avg_ms"])])
 country_stats={}
 # Remove obsolete country-specific subscription files.
 for cc in ("tr","nl"):
  for proto in ("vless","vmess"):
   for suffix in (".txt","-plain.txt"):
    (OUT/f"{proto}-{cc}{suffix}").unlink(missing_ok=True)
 for cc,flag in FLAGS.items():
  country_stats[cc]={}
  for proto in ("vless","vmess"):
   selected=[n for n in accepted if n["country"]==cc and n["protocol"]==proto]
   country_stats[cc][proto]=len(selected)
   write_sub(f"{proto}-{cc.lower()}",[flag_link(n["uri"],flag) for n in selected])
 (OUT/"unsupported.json").write_text(json.dumps(unsupported,ensure_ascii=False,indent=2))
 details=[]
 for n in nodes:
  details.append({k:n.get(k) for k in ("id","protocol","host","port","ip","country","tcp_ok","tcp_ms","tcp_error","xray_successes","xray_avg_ms","xray_tests")} | {"accepted":n in accepted,"reason":"accepted" if n in accepted else "TCP failed" if not n["tcp_ok"] else "country not allowed/unknown" if n.get("country") not in FLAGS else f"fewer than {n.get('xray_minimum_successes',MIN_OK)}/{n.get('xray_attempts_required',TESTS)} Xray checks"})
 successful=[n["xray_avg_ms"] for n in accepted if n.get("xray_avg_ms") is not None]
 report={"generated_at":datetime.now(timezone.utc).isoformat(),"duration_seconds":round(time.time()-started,2),"schedule":"17 */3 * * * UTC","test_target":TEST_URL,"sources":[f"https://t.me/s/{channel}" for channel in TG_SOURCES]+SOURCES,"source_stats":{"telegram":telegram_stats},"telegram_window":{"mode":"latest_pages_rolling","max_pages_per_channel":PAGES,"restarts_from_latest_each_run":True,"older_pages_outside_window_excluded":True},"policy":{"countries":list(FLAGS),"default_xray_attempts":TESTS,"default_minimum_successes":MIN_OK,"country_overrides":{},"under_300ms_exclusive":True},"totals":{"raw_lines":len(raw),"unique_links":len(unique),"duplicates":dup,"parsed":parsed_count,"unique_configs":len(nodes),"all_unique_subscription":len(nodes),"semantic_duplicates":semantic_duplicates,"tcp_success":sum(n["tcp_ok"] for n in nodes),"country_candidates":len(candidates),"xray_tested":len(tested),"accepted":len(accepted),"vless":len(by["vless"]),"vmess":len(by["vmess"]),"vless_under_300ms":len(under),"unsupported":len(unsupported)},"country_stats":country_stats,"latency_ms":{"mean_of_node_means":round(sum(successful)/len(successful),2) if successful else None,"min":min(successful) if successful else None,"max":max(successful) if successful else None},"errors":errors,"geo_errors":geo_errors,"nodes":details}
 (OUT/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
 print(json.dumps(report["totals"]))
 # Never report a healthy-looking empty run when GeoIP failed for every public IP.
 if ipmap and not geos:
  raise SystemExit("GeoIP lookup failed for every candidate IP; see sub/report.json geo_errors.")
if __name__=="__main__": main()

"""Cold-cache low-network browser smoke. Uses Chromium and Playwright only in dev/CI.
Not a formal WCAG assessment or evidence of mobile field performance.
"""
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]

with socket.socket() as s:
 s.bind(('127.0.0.1',0)); port=s.getsockname()[1]
# Use a disposable local database so the visual and journey checks run on real synthetic
# fixture content without touching an operator or developer database.
scratch=tempfile.TemporaryDirectory(prefix="civic-ci-")
qa_env={**os.environ, "APP_DB":str(Path(scratch.name)/"test.sqlite3"), "APP_PREVIEW_MODE":"0", "APP_ALLOW_INSECURE_LOCAL_COOKIES":"1"}
subprocess.run([sys.executable,"-c","from app import seed_demo; seed_demo()"],
               cwd=ROOT,env=qa_env,check=True,stdout=subprocess.DEVNULL)
subprocess.run([sys.executable, "-c",
                "from moderation import create_user; create_user('visual-operator', 'synthetic-review-password-2026', 'admin')"],
               cwd=ROOT, env=qa_env, check=True, stdout=subprocess.DEVNULL)
process=subprocess.Popen([sys.executable,'-m','uvicorn','app:app','--host','127.0.0.1','--port',str(port),'--log-level','error'],cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env=qa_env)
try:
 import urllib.request
 for i in range(60):
  try:
   with urllib.request.urlopen(f'http://127.0.0.1:{port}/',timeout=.5) as r:
    if r.status==200:break
  except Exception: time.sleep(.1)
 else:raise RuntimeError('Server did not start')
 with sync_playwright() as p:
  system_chromium=os.environ.get('CHROMIUM_EXECUTABLE')
  kwargs={'headless':True,'args':['--no-sandbox']}
  if system_chromium:kwargs['executable_path']=system_chromium
  browser=p.chromium.launch(**kwargs)
  ctx=browser.new_context(viewport={'width':375,'height':812},is_mobile=True,device_scale_factor=1,has_touch=True,service_workers='block')
  page=ctx.new_page();client=ctx.new_cdp_session(page)
  client.send('Network.enable')
  client.send('Network.setCacheDisabled',{'cacheDisabled':True})
  # Representative throttled profile; actual 3G varies. Set 400ms RTT and ~400 Kbit/s downstream.
  client.send('Network.emulateNetworkConditions',{'offline':False,'latency':400,'downloadThroughput':50_000,'uploadThroughput':20_000,'connectionType':'cellular3g'})
  client.send('Emulation.setCPUThrottlingRate',{'rate':4})
  received={'bytes':0,'count':0}
  def on_end(params):
   received['bytes']+=int(params.get('encodedDataLength',0));received['count']+=1
  script_ids=set()
  def script_type(params):
   if params.get('type')=='Script': script_ids.add(params['requestId'])
  def script_end(params):
   if params['requestId'] in script_ids:
    received['js']+=int(params.get('encodedDataLength',0))
  received['js']=0
  client.on('Network.responseReceived',script_type)
  client.on('Network.loadingFinished',on_end)
  client.on('Network.loadingFinished',script_end)
  t=time.perf_counter()
  page.goto(f'http://127.0.0.1:{port}/',wait_until='domcontentloaded',timeout=30000)
  page.get_by_role('heading',level=1).first.wait_for(state='visible')
  first=round((time.perf_counter()-t)*1000)
  page.wait_for_load_state('networkidle',timeout=12000)
  total=received['bytes']
  horizontal=page.evaluate('document.documentElement.scrollWidth > window.innerWidth + 1')
  page.keyboard.press('Tab')
  focus=page.evaluate('document.activeElement?.getAttribute("href")')
  errors=[]
  if horizontal:errors.append('horizontal scrolling at 375px')
  if focus!='#main':errors.append('skip link not first keyboard target')
  if first>3000:errors.append(f'first useful heading took {first}ms, target <=3000ms')
  if total>100*1024:errors.append(f'cold first route transferred {total}B, target <=102400B')
  if received['js']>40*1024:errors.append('entry JavaScript exceeded 40 KiB')
  # Render actual product screenshots for the human review, not mockup artwork.
  review_dir=ROOT/'artifacts'
  review_dir.mkdir(exist_ok=True)
  page.evaluate('document.activeElement?.blur()')
  page.screenshot(path=str(review_dir/'civic-mobile.png'),full_page=True)
  desktop=browser.new_page(viewport={'width':1280,'height':840},device_scale_factor=1)
  desktop.goto(f'http://127.0.0.1:{port}/',wait_until='networkidle')
  assert desktop.locator('.cir-actions .action').inner_text().strip() == 'Start a report'
  desktop.screenshot(path=str(review_dir/'civic-desktop.png'),full_page=True)
  desktop.close()
  cold_count,cold_js=received['count'],received['js']
  client.send('Network.setCacheDisabled',{'cacheDisabled':False})
  # Prime the regular browser cache, then measure a same-profile second visit.
  page.goto(f'http://127.0.0.1:{port}/',wait_until='networkidle')
  received.update(bytes=0,count=0,js=0)
  t=time.perf_counter()
  page.goto(f'http://127.0.0.1:{port}/',wait_until='domcontentloaded')
  page.get_by_role('heading',level=1).first.wait_for(state='visible')
  warm_heading_ms=round((time.perf_counter()-t)*1000)
  page.wait_for_load_state('networkidle')
  axe_source=(ROOT/'node_modules/axe-core/axe.min.js').read_text()
  a11y=[]
  for width in (320,360,375,390,430,1280):
   a11y_page=browser.new_page(viewport={'width':width,'height':840})
   a11y_page.goto(f'http://127.0.0.1:{port}/')
   a11y_page.evaluate(axe_source)
   ids=a11y_page.evaluate('async () => (await axe.run()).violations.map(v=>v.id)')
   reflow=a11y_page.evaluate('document.documentElement.scrollWidth <= innerWidth+1')
   a11y.append({'width':width,'axe_violations':ids,'reflow_ok':reflow})
   if ids or not reflow:errors.append(f'accessibility smoke failed at {width}px')
   a11y_page.close()
  # Operator workspace: sign in against the disposable synthetic database,
  # then check mobile and desktop review layouts as real rendered pages.
  staff_a11y=[]
  for width, name in ((375,'mobile'),(1280,'desktop')):
   operator=browser.new_page(viewport={'width':width,'height':812},device_scale_factor=1)
   operator.goto(f'http://127.0.0.1:{port}/staff/login')
   operator.get_by_label('Username').fill('visual-operator')
   operator.get_by_label('Password').fill('synthetic-review-password-2026')
   operator.get_by_role('button',name='Sign in').click()
   operator.get_by_role('heading',name='Community review desk').wait_for(timeout=6000)
   operator.screenshot(path=str(review_dir/f'civic-review-{name}.png'),full_page=True)
   overflow=operator.evaluate('document.documentElement.scrollWidth > innerWidth + 1')
   operator.evaluate(axe_source)
   violations=operator.evaluate('async () => (await axe.run()).violations.map(v=>({id:v.id,nodes:v.nodes.slice(0,8).map(n=>({target:n.target,summary:(n.failureSummary||"").slice(0,350)}))}))')
   if violations:
    print('REVIEW_DESK_ACCESSIBILITY '+json.dumps({'width':width,'violations':violations}),flush=True)
   violation_ids=[v['id'] for v in violations]
   staff_a11y.append({'width':width,'horizontal_scroll':overflow,'axe_violations':violation_ids})
   if overflow or violation_ids:
    errors.append(f'authenticated review desk failed at {width}px: overflow={overflow} axe={violation_ids}')
   operator.get_by_role('link',name='My account').click()
   operator.get_by_role('heading',name='Protect your account.').wait_for(timeout=5000)
   if width==375:
    operator.screenshot(path=str(review_dir/'civic-account-mobile.png'),full_page=True)
   account_overflow=operator.evaluate('document.documentElement.scrollWidth > innerWidth + 1')
   if account_overflow:
    errors.append(f'account form overflow at {width}px')
   operator.close()
  form_page=browser.new_page(viewport={'width':320,'height':700}, is_mobile=True, has_touch=True)
  form_page.goto(f'http://127.0.0.1:{port}/')
  form_page.get_by_role('link',name='Start a report',exact=True).first.click()
  form_page.get_by_label('Issue type',exact=True).last.select_option('Road')
  form_page.get_by_label('Short title').fill('Fictional road issue')
  form_page.get_by_label('What happened?').fill('A fictional road issue for the browser verification.')
  form_page.get_by_label('Location or landmark').fill('Fictional civic square')
  form_page.get_by_role('button',name='Send report for review').click()
  try:
   form_page.get_by_role('heading',name='Report received').wait_for(timeout=7000)
  except Exception:
   print(json.dumps({
    'form_failure_url': form_page.url,
    'form_failure_body': form_page.locator('body').inner_text()[:1400],
    'form_validation': form_page.locator('form[action="/report"]').evaluate(
       '(f) => ({valid:f.checkValidity(), fields:Array.from(f.elements).filter(e=>e.willValidate).map(e=>({name:e.name,valid:e.checkValidity(),message:e.validationMessage}))})'
    ) if form_page.locator('form[action="/report"]').count() else 'no form'
   }, indent=2), flush=True)
   raise
  form_page.close()
  result={'route':'/','viewport':'375x812','network':'400ms RTT, 400kbps downstream, 4x CPU throttle','first_useful_heading_ms':first,'encoded_transfer_bytes':total,'requests':cold_count,'entry_js_transfer_bytes':cold_js,'warm_heading_ms':warm_heading_ms,'warm_transfer_bytes':received['bytes'],'a11y':a11y,'staff_a11y':staff_a11y,'horizontal_scroll':horizontal,'first_tab_href':focus,'failures':errors}
  print(json.dumps(result,indent=2))
  ctx.close();browser.close()
  if errors:sys.exit(1)
finally:
 process.terminate()
 try:process.wait(timeout=5)
 except subprocess.TimeoutExpired:process.kill()
 scratch.cleanup()

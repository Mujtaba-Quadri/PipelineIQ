"""Run through launch.py --test in an isolated schema."""
import csv
import io
import json
import os
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import httpx

url="http://127.0.0.1:8101"
client=httpx.Client(base_url=url+"/api/",headers={"X-Pipeline":"1"},timeout=45,trust_env=False)
def post(path,body,status=200):
    r=client.post(path,json=body)
    assert r.status_code==status,(path,r.status_code,r.text[:350])
    return r

assert client.get("shop").status_code==401
assert client.get("workspace").status_code==401
assert client.get("traces").status_code==401
assert httpx.post("http://127.0.0.1:8112/api/analyze",json={},trust_env=False).status_code==401
post("login",{"key":"incorrect"},401)
post("login",{"key":os.environ["OWNER_KEY"]})
print("PASS: authentication, private engine")
ws=client.get("workspace").raise_for_status().json()
sql=ws["sql"]
assert len(post("analyze",dict(sql=sql,failed="raw.orders")).json()["affected"])==4
post("analyze",dict(sql="drop table jobs",failed="jobs"),400)
large=sql+"\n"+"\n".join(f"CREATE VIEW branch_{i} AS SELECT * FROM raw.orders;" for i in range(1250))
assert len(post("analyze",dict(sql=large,failed="raw.orders")).json()["affected"])==1254
post("definition",dict(sql=sql,failed="raw.orders"))
print("PASS: graph and SQL beyond old input cap")
job="test_"+uuid.uuid4().hex
post("jobs",{"name":job,"seconds":5})
post("jobs",{"name":"bad","seconds":0},400)
token={"Authorization":"Bearer "+os.environ["INGEST_KEY"]}
def send(i):
    r=httpx.post(url+"/api/events",json=dict(job=job,status="success",eventId=str(i),durationMs=1000+i*20),headers=token,trust_env=False,timeout=20)
    return r.raise_for_status().json()["duplicate"]
with ThreadPoolExecutor(2) as pool:
    assert sorted(pool.map(send,[0,0]))==[False,True]
for i in range(1,12):
    assert not send(i)
post("events",dict(job=job,status="running",durationMs=200,eventId="0"),409)
event=dict(job=job,status="success",durationMs=99999,eventId="slow")
assert post("events",event).json()["analysis"]["flagged"]
post("events",dict(job=job,status="failure",durationMs=100,eventId="failed"))
runs=client.get("history",params={"job":job}).json()
assert len(runs)==14 and runs[0]["status"]=="failure"
print("PASS: concurrent duplicate, conflict, complete live baseline, slowdown, failure history")
archive=client.get("traces").raise_for_status().json()
assert len(archive["groups"])==48 and sum(archive["files"].values())==135
reader=csv.DictReader(io.StringIO(client.get("traces?csv=true").raise_for_status().text))
count=flags=0
for row in reader:
    count+=1
    flags+=int(row["flag"])
assert count==archive["total"]==103976 and flags==archive["flags"]
print("PASS: full archive export",count,flags)
time.sleep(5.2)
assert next(j for j in client.get("workspace").json()["jobs"] if j["name"]==job)["late"]
post("logout",{})
assert client.get("workspace").status_code==401
print("PASS: overdue and logout")
import subprocess
subprocess.run([sys.executable,"signal_job.py",job,"--run",sys.executable,"-c","print('test worker')"],check=True)
post("login",{"key":os.environ["OWNER_KEY"]})
last=client.get("history",params={"job":job}).json()
assert [e["status"] for e in last[:2]]==["success","running"]
print("PASS: real command monitoring and recovery")
import shop_checks
shop_checks.check(client,post)
if os.environ.get("PI_BROWSER"):
    sys.path.insert(0,os.environ["PI_BROWSER"])
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="chrome",headless=True)
        page=browser.new_page(viewport={"width":1360,"height":900})
        page.set_default_timeout(10000)
        errors=[]
        page.on("pageerror",lambda err:errors.append(str(err)))
        page.goto(url)
        page.locator("input[type=password]").fill(os.environ["OWNER_KEY"])
        page.get_by_text("Sign in",exact=True).click()
        page.wait_for_selector(".react-flow__node")
        assert page.locator(".react-flow__node").count()==7
        page.wait_for_timeout(600)
        page.screenshot(path=".local/map.png")
        page.locator(".react-flow__node").filter(has_text="clean_orders").click()
        page.wait_for_function("document.querySelector('.metrics b')?.textContent === '3'")
        with page.expect_download() as result:
            page.get_by_text("Export report").click()
        assert json.loads(result.value.path().read_text())["graph"]["root"]=="clean_orders"
        page.get_by_text("Monitors",exact=True).first.click()
        page.get_by_text("Save monitor").click()
        page.get_by_text("Record test event").click()
        page.get_by_text("Manual test event",exact=True).first.wait_for()
        page.get_by_text("Anomalies",exact=True).click()
        page.wait_for_selector("tbody tr")
        assert page.locator("tbody tr").count()==48
        page.locator("select").select_option("montage")
        page.set_viewport_size({"width":390,"height":850})
        assert page.evaluate("document.body.scrollWidth<=innerWidth")
        page.get_by_text("Sign out").click()
        page.wait_for_selector("input[type=password]")
        assert not errors,errors
        browser.close()
        print("PASS: browser sign-in, graph, report, monitor, archive, mobile and logout")

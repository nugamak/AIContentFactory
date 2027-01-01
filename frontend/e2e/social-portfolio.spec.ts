import {expect,test} from "@playwright/test";
import {fixtureResponses} from "./fixtures/review-r409";

test.use({serviceWorkers:"block"});
for(const [lang,width] of [["en",820],["ru",360]] as const) {
  test("FIXTURE stale catalog disables sending and no external links for uncertain receipts "+lang,async({page})=>{
    const data=fixtureResponses();data["/api/ui/preferences"]={language:lang};
    data["/api/accounts"]=[{slug:"gaming",name:"Gaming",id:"fixture",status:"ACTIVE"}];
    const en=lang==="en";
    const hub={mode:"MOCK",timezone:"UTC",providers:[{platform:"X",required_scopes:["tweet.write"],external_id_example:"42",live_gate:""}],
      connections:[{id:"d",platform:"X",label:"Pending",external_id:"42",version:2,auth_state:"MOCK_GRANTED",scopes:[],
        diagnosis:{state:"MISSING_SCOPES",missing_scopes:["tweet.write"],live_verified:false}}],
      masters:[],jobs:[],templates:[],existing:[
        {platform:"YOUTUBE",external_id:"u",job_id:"j1",state:"UPLOAD_ACCEPTED",post_id:"abcdefgh123",
          mode:"OPERATOR",provenance:"OAUTH",post_url:"https://www.youtube.com/watch?v=abcdefgh123"},
        {platform:"YOUTUBE",external_id:"v",job_id:"j2",state:"UPLOAD_ACCEPTED",post_id:"abcdefgh124",
          mode:"FIXTURE",provenance:"FIXTURE",post_url:"https://www.youtube.com/watch?v=abcdefgh124"},
        {platform:"YOUTUBE",external_id:"w",job_id:"j3",state:"UPLOAD_ACCEPTED",post_id:"abcdefgh125",
          mode:"OPERATOR",provenance:"OAUTH",post_url:"https://example.invalid/foreign"},
        {platform:"X",external_id:"z",job_id:"j4",state:"PUBLISH_STATUS_UNKNOWN",post_id:null,mode:"OPERATOR",provenance:"LOCAL_RECORD"}
      ]};
    let writes=0,probes=0;
    await page.route("**/api/**",route=>{
      const path=new URL(route.request().url()).pathname;
      if(route.request().method()!=="GET"){writes++;return route.fulfill({status:403,json:{}});}
      if(path==="/api/accounts/gaming/social/connections/d/diagnosis"){probes++;return route.fulfill({
        json:{state:"CREDENTIAL_MISSING",missing_scopes:[],live_verified:false,revision:2}});}
      if(path==="/api/accounts/gaming/social")return route.fulfill({json:hub});
      if(path==="/api/accounts/gaming/social/daily")return route.fulfill({json:{timezone:"UTC",profile:null,plan_options:[],source_runs:[],entries:[{
        id:"daily",stage:"PLANNED",day:"2026-11-27",plan_name:"Story",plan_version:1,scenario:"Fixture",candidate_runs:[],
        brief:{cast:[],cards:{"camera.test":{version:2,sha256:"c".repeat(64),name:{ru:"Закреплённая камера",en:"Pinned camera"}},
          "light.custom":{version:1,sha256:"d".repeat(64)}},shots:[{start_s:0,end_s:15,scene:"Test",action:"Action",
          camera:"camera.test",light:"light.custom",style:"style.unspecified"}]}}]}});
      return route.fulfill(path in data?{json:data[path]}:{status:404,json:{}});
    });
    await page.addInitScript(value=>localStorage.setItem("aicf.lang",value),lang);
    await page.setViewportSize({width,height:900});await page.goto("/a/gaming/social");
    await expect(page.getByText(new RegExp(en?"Missing permissions":"Недостающие разрешения"))).toBeVisible();
    expect(probes).toBe(0);
    await page.getByRole("button",{name:en?"Check cached access":"Проверить локальный доступ"}).press("Enter");
    await expect(page.getByText(en?"No cached credential.":"Сохранённый доступ отсутствует.",{exact:true})).toBeVisible();
    expect(probes).toBe(1);
    const composer=page.getByRole("region",{name:en?"Prepare a publication":"Подготовка публикации",exact:true});
    await expect(composer.getByRole("checkbox",{name:"X · Pending"})).toHaveCount(0);
    await expect(composer.getByRole("button",{name:en?"Schedule local simulation":"Запланировать имитацию"})).toBeDisabled();
    const link=page.getByRole("link",{name:en?"Open on YouTube":"Открыть на YouTube",exact:true});
    await expect(link).toHaveCount(1);await expect(link).toHaveAttribute("href","https://www.youtube.com/watch?v=abcdefgh123");
    const daily=page.getByRole("region",{name:en?"Daily production":"Ежедневная подготовка"});
    await daily.getByText(en?"Profile, assignments and Review handoff":"Профиль, задания и передача в Review",{exact:true}).click();
    await daily.getByText(en?/Assignment details/:/Состав задания/).click();
    await expect(daily.getByText((en?"Pinned camera":"Закреплённая камера")+" · light.custom · style.unspecified",{exact:true})).toBeVisible();
    await expect(daily.getByText("camera.test",{exact:true})).toBeHidden();
    await daily.getByText(en?"Pinned card versions":"Закреплённые версии карточек",{exact:true}).click();
    await expect(daily.getByText("camera.test",{exact:true})).toBeVisible();
    await expect(daily.getByText("c".repeat(64),{exact:true})).toBeVisible();
    expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBeTruthy();
    expect(writes).toBe(0);
  });
}

for(const lost of [false,true]) test("FIXTURE replacement of a historical daily decision requires the selected approval and previous pin · "+(lost?"lost reply":"saved"),async({page})=>{
  const data=fixtureResponses();data["/api/ui/preferences"]={language:"en"};
  const slug="gaming",root="/api/accounts/"+slug+"/social",run="run-one";
  data["/api/accounts"]=[{slug,name:"Gaming",id:"one",status:"ACTIVE"}];
  const previous={item_id:"clip",edit_id:"v1",decision_id:"d1",artifact_id:"m1",sha256:"a".repeat(64),rights_version:1};
  const next={...previous,edit_id:"v2",decision_id:"d2",artifact_id:"m2",sha256:"b".repeat(64)};
  let pinned=previous;
  const writes:unknown[]=[];
  await page.route("**/api/**",route=>{
    const req=route.request(),path=new URL(req.url()).pathname;
    if(req.method()==="POST"&&path===root+"/daily/entries/entry/bind-master"){
      writes.push(req.postDataJSON());pinned=next;return lost?route.abort("connectionreset"):route.fulfill({json:{}});
    }
    if(req.method()!=="GET"){writes.push(req.method()+" "+path);return route.fulfill({status:403,json:{}});}
    if(path===root)return route.fulfill({json:{mode:"MOCK",timezone:"UTC",providers:[],connections:[],jobs:[],existing:[],
      masters:[{...next,label:"New cut",duration_us:15000000,run_id:run,rights_class:"OWN"}]}});
    if(path===root+"/daily")return route.fulfill({json:{timezone:"UTC",profile:null,plan_options:[],source_runs:[],
      entries:[{id:"entry",day:"2026-11-27",stage:"MASTER_BOUND",plan_name:"Daily",character_name:"Cast",scenario:"Local",
        run_id:run,master:pinned,candidate_runs:[],job_id:null,job_state:null,preview_sha256:null}]}});
    return route.fulfill(path in data?{json:data[path]}:{status:404,json:{}});
  });
  await page.addInitScript(()=>localStorage.setItem("aicf.lang","en"));await page.goto("/a/gaming/social");
  const daily=page.getByRole("region",{name:"Daily production",exact:true});
  await daily.getByText("Profile, assignments and Review handoff",{exact:true}).click();
  const replace=daily.getByRole("button",{name:"Replace pinned master",exact:true});
  await expect(replace).toBeDisabled();
  await expect(daily.getByText(previous.sha256,{exact:true})).toBeVisible();
  await daily.getByLabel("Approved master for this run").selectOption({index:1});
  await expect(replace).toBeEnabled();expect(writes).toEqual([]);
  await replace.press("Enter");
  await expect(replace).toHaveCount(0);
  await expect(daily.getByText(next.sha256,{exact:true})).toBeVisible();
  if(lost) await expect(daily.getByText("Selected master pinned.",{exact:true})).toBeVisible();
  await expect(daily).not.toContainText("Check the current version");
  expect(writes).toEqual([{...next,expected_previous:previous}]);
});

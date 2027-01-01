"use strict";
const $=id=>document.getElementById(id);
// Resolve beside this script even when opening a prepared copy under local/.
const iconRoot=location.protocol==="file:"&&!location.hostname&&document.currentScript.src.startsWith("file:///")
  ?new URL("./local/icons/",document.currentScript.src):null;
function addPortrait(node,card){
  const name=card.raw.image;
  if(!iconRoot||typeof name!=="string"||!/^[A-Za-z0-9][A-Za-z0-9_]{0,95}_R[0-9]{1,2}[a-z]?_Thumbnail\.webp$/.test(name))return;
  const picture=el("img");
  picture.alt="";
  picture.title=card.style;
  picture.loading="lazy";
  picture.className="portrait";
  picture.addEventListener("error",()=>picture.remove(),{once:true});
  picture.src=new URL(name,iconRoot).href;
  node.prepend(picture);
}
const groups={ring:"戒指",earring:"耳环",bracelet:"手环",necklace:"项链",soul:"魂",charm:"吊饰",orb:"宝玉",chip:"芯片",module:"增幅器"};
const caps={SS:4,SSR:4,S:10,A:20};
const fresh=()=>({characters:{},styles:{},equipment:{},squad_sync:{},skill_state:{},orb_activation:{}});
let account=fresh(), tables={}, cards=[], gear=[], selected=null, page="cards", dirty=false;
function el(tag,content){
  const node=document.createElement(tag);
  if(content!=null)node.textContent=String(content);
  return node;
}
function notify(msg,error=false){
  $("notice").textContent=msg;
  $("notice").classList.toggle("error",error);
}
function count(){
  const n=Object.values(account.styles).filter(v=>v.owned).length;
  const total=Object.values(account.equipment).flat().reduce((s,e)=>s+e.quantity,0);
  $("summary").textContent="已持有 "+n+" 个风格 · 已录 "+total+" 件装备";
  $("save").disabled=!n||!cards.length;
}
function change(){
  dirty=true;
  count();
  notify("更改在当前页面。关页前请导出账号。");
}
function opt(value,title){
  const node=el("option",title);
  node.value=value;
  return node;
}
function select(name,items,initial,handler){
  const node=el("select");
  node.setAttribute("aria-label",name);
  node.append(opt("","未填"),...items.map(([k,v])=>opt(k,v)));
  node.value=initial??"";
  node.onchange=()=>{handler(node.value);change()};
  return node;
}
function yn(name,rec,k){
  return select(name,[[1,"已解锁"],[0,"未解锁"]],rec[k]==null?"":Number(rec[k]),v=>{
    if(v==="")delete rec[k];else rec[k]=v==="1";
  });
}
function number(name,value,lo,hi,handler){
  const node=el("input");
  Object.assign(node,{type:"number",min:lo,max:hi,step:1,value:value??"",placeholder:"—"});
  node.setAttribute("aria-label",name);
  node.addEventListener("change",()=>{
    const n=node.value===""?null:Number(node.value);
    if(!node.validity.valid||(n!==null&&(!Number.isInteger(n)||n<lo||n>hi))){
      node.value=value??"";
      notify(name+" 请输入 "+lo+" 至 "+hi+" 的整数。",true);
      return;
    }
    value=n;
    handler(n);
    change();
  });
  return node;
}
function field(parent,name,input){
  const node=el("label",name);
  node.append(input);
  parent.append(node);
}
function setValue(record,key,v){
  if(v==null)delete record[key];else record[key]=v;
}
function cell(tr,child,title){
  const td=el("td");
  td.append(child);
  if(title)td.dataset.label=title;
  tr.append(td);
  return td;
}
function keyOK(s){
  return typeof s==="string"&&/^[A-Za-z0-9_][A-Za-z0-9_.@-]{0,115}$/.test(s)&&!s.includes("..")&&!Object.hasOwn(Object.prototype,s);
}
// Accept the same direct and two-branch structures as the resource ledger.
// Both a file import and a generated page must provide the evidence themselves.
function spendsAllSP(s){
  if(s.passive||s.consume_type!=="Sp"||s.sp_cost!==-1)return false;
  function direct(skill){
    const part=skill.parts?.[0];
    return Array.isArray(skill.parts)&&skill.parts.length===1&&part?.skill_type==="AttackBySp"
      &&(!Object.hasOwn(part,"target_type")||part.target_type===skill.target_type)
      &&!part.cond&&!part.hit_condition&&!part.target_condition;
  }
  if(direct(s))return true;
  const p=s.parts?.[0], choices=p?.strval;
  if(!Array.isArray(s.parts)||s.parts.length!==1||p?.skill_type!=="SkillCondition"
      ||typeof p.cond!=="string"||!p.cond.trim()||p.target_type!==s.target_type
      ||p.target_condition||p.hit_condition||!Array.isArray(choices)||choices.length!==2
      ||choices[0]?.id===choices[1]?.id)return false;
  const keys=["sp_cost","consume_type","target_type","hit_count","use_count","interval_turn"];
  return choices.every(c=>Number.isSafeInteger(c?.id)&&c.is_strval===true&&c.passive==null&&!c.cond
    &&keys.every(k=>s[k]!=null&&JSON.stringify(c[k])===JSON.stringify(s[k]))&&direct(c));
}
function getSkills(row){
  return row.skills.map(s=>{
    const unit={Sp:"SP",Ep:"EP",Token:"令牌"}[s.consume_type];
    let cost=s.passive?"被动":!unit||s.sp_cost<0?"条件消耗":s.sp_cost+" "+unit;
    if(spendsAllSP(s))cost="全部 SP";
    return (tables.zhTW?.skill?.name?.[s.label]||s.name)+" · "+cost;
  });
}
function focusCard(card){
  selected=card.id;
  document.querySelectorAll("#list tr").forEach(tr=>tr.classList.toggle("current",tr.dataset.key===selected));
  const box=$("detail");
  box.replaceChildren(el("h2",card.name),el("p",card.style));
  addPortrait(box,card);
  const info=account.characters[card.char]??{};
  for(const [k,title,min,max] of [["level","角色等级",1,200],["reincarnation","转生次数",0,20],["title_rank","称号等级",1,15]]){
    field(box,title,number(title,info[k],min,max,v=>{
      setValue(info,k,v);
      account.characters[card.char]=info;
    }));
  }
  field(box,"大师技能",yn("大师技能",account.skill_state,card.char+"|master"));
  const rec=account.styles[card.id];
  if(rec?.owned){
    const sk=card.id+"|slots";
    field(box,"可用技能格",number("可用技能格",account.skill_state[sk],1,12,v=>setValue(account.skill_state,sk,v)));
    field(box,"宝珠强化",yn("宝珠强化",rec,"orb_complete"));
    const flat=rec.latent_levels!==undefined;
    const prop=flat?"latent_levels":"latent_nodes";
    const fold=el("details");
    fold.append(el("summary",flat?"潜能 · 旧存档的属性加值":"潜能 · 游戏内等级"));
    fold.append(el("p",flat?"直接填写属性增量，不再乘二。":"每级增加 2 点基础值。未确认的属性留空。"));
    for(const [key,title] of Object.entries({str:"力量",dex:"灵巧",con:"体力",spr:"精神",wis:"智力",luk:"运气"})){
      field(fold,title,number("潜能"+title,rec[prop]?.[key],0,flat?100:15,v=>{
        const levels=rec[prop]??={};
        setValue(levels,key,v);
        if(!Object.keys(levels).length)delete rec[prop];
      }));
    }
    box.append(fold);
    const orbList=(tables.accessories||[]).filter(item=>/^Acc\.Orb/.test(item.label)&&item.skill?.length);
    if(orbList.length){
      const orbs=el("details");
      orbs.append(el("summary","已习得的宝玉技能"),el("p","按角色登记。未习得的技能需要实际装备宝玉。"));
      for(const item of orbList){
        const name=item.skill.map(s=>tables.zhTW?.skill?.name?.[s.label]||s.name).join("、");
        const key=card.char+"|"+item.label;
        field(orbs,name,select(name,[[1,"已习得"],[0,"未习得"]],account.orb_activation[key]==null?"":Number(account.orb_activation[key]),
          v=>setValue(account.orb_activation,key,v===""?null:v==="1")));
      }
      box.append(orbs);
    }
  }
  box.append(el("h3","风格自带技能"));
  for(const line of getSkills(card.raw))box.append(el("p",line));
  box.append(el("p","此处显示基础消耗，实际以技能条件为准。"));
}
function rowCard(card){
  const rec=account.styles[card.id]??{owned:false}, tr=el("tr");
  tr.dataset.key=card.id;
  tr.classList.toggle("current",selected===card.id);
  const tick=el("input");
  tick.type="checkbox";
  tick.checked=rec.owned;
  tick.setAttribute("aria-label","持有 "+card.name+" "+card.style);
  cell(tr,tick);
  const who=el("button",card.name);
  addPortrait(who,card);
  who.onclick=()=>{
    focusCard(card);
    if(matchMedia("(max-width:920px)").matches)$("detail").scrollIntoView({block:"nearest"});
  };
  who.append(el("small",card.team));
  cell(tr,who);
  cell(tr,el("b",card.tier)).append(card.style);
  const lb=number(card.id+" 突破",rec.breakthrough,0,caps[card.tier],v=>setValue(rec,"breakthrough",v));
  const lv=number(card.id+" 风格等级",rec.style_level,0,200,v=>setValue(rec,"style_level",v));
  const bloom=yn(card.id+" 开花",rec,"blossomed");
  cell(tr,lb,"突破");
  cell(tr,lv,"风格等级");
  cell(tr,bloom,"开花");
  function refresh(){for(const node of [lb,lv,bloom])node.disabled=!rec.owned}
  refresh();
  tick.onchange=()=>{
    rec.owned=tick.checked;
    account.styles[card.id]=rec;
    change();
    refresh();
    focusCard(card);
    if(!tick.checked&&$("own").checked)render();
  };
  return tr;
}
function copies(item){
  const buckets=item.group==="chip"?["chip","module"]:[item.group];
  return buckets.flatMap(group=>account.equipment[group]||[]).filter(x=>x.item_id===item.id);
}
const socketStats={str:"力量",dex:"灵巧",con:"体力",spr:"精神",wis:"智力",luk:"运气",dp:"DP",hp:"HP",critical_rate:"暴击率"};
const gemGroups=new Set(["ring","earring","bracelet","necklace","soul"]);
function validGem(g,legacy=false){
  if(!g||!["open","pending","locked"].includes(g.state)||Object.keys(g).some(k=>!["state","stat","value"].includes(k)))return false;
  if(g.stat==null)return g.state!=="open"&&g.value==null;
  if(typeof g.stat!=="string"||!Object.hasOwn(socketStats,g.stat))return false;
  if(g.value==null)return g.state!=="open";
  if(g.stat==="critical_rate")return Number.isFinite(g.value)&&g.value>0&&g.value<=100;
  const big=g.stat==="dp"||g.stat==="hp";
  return Number.isInteger(g.value)&&g.value>=(legacy&&!big?0:1)&&g.value<=(big?999:3);
}
function gemText(g){
  if(!g)return "未登记";
  const stat=g.stat?socketStats[g.stat]+(g.value==null?"":" +"+g.value+(g.stat==="critical_rate"?"%":"")):"";
  return g.state==="open"?stat:((g.state==="locked"?"锁定":"待核")+(stat?" · "+stat:""));
}
function attributes(raw,row){
  const names={Power:"力",Dexterity:"巧",Toughness:"体",Spirit:"精",Wisdom:"智",Luck:"运",Dp:"DP",Hp:"HP",Sp:"SP"};
  const amount=row.item_id?.split("@")[1];
  const picked=amount&&raw.rng_eff?.length===1
    ?[raw.rng_eff[0].find(e=>String(e.value?.[0])===amount)]
    :(row.rolls||[]).map((id,i)=>raw.rng_eff?.[i]?.[id]);
  const parts=[];
  for(const e of [...(raw.effects||[]),...picked]){
    if(e&&Object.hasOwn(names,e.type)&&["RealNumber","Addition"].includes(e.value_type)&&!e.condition&&Number.isFinite(e.value?.[0]))
      parts.push(names[e.type]+" "+e.value[0]);
  }
  if(picked.some(x=>!x)||picked.length!==(raw.rng_eff||[]).length)parts.push("随机属性待核");
  if(row.soul_level!=null)parts.push("魂 Lv."+row.soul_level);
  return parts.join("　");
}
function editGem(item,row,ref,pos){
  const old=row.options?.[pos],doc=el("dialog"),form=el("form");
  doc.className="gear-dialog";
  doc.setAttribute("aria-label","更正单孔");
  const state=el("select"),stat=el("select"),value=el("input");
  state.append(opt("open","已开孔"),opt("pending","待核"),opt("locked","锁定"));
  state.value=old?.state||"open";
  stat.append(opt("","选择属性"),...Object.entries(socketStats).map(([k,v])=>opt(k,v)));
  stat.value=old?.stat||"";
  value.type="number";value.step="any";value.value=old?.value??"";
  const hint=el("p"),err=el("p");
  err.setAttribute("role","alert");err.className="error";
  form.append(el("h2",item.name+" · 第 "+(pos+1)+" 孔"),el("p",attributes(item.raw,row)));
  field(form,"状态",state);field(form,"属性",stat);field(form,"数值",value);
  function refresh(){
    const big=stat.value==="hp"||stat.value==="dp",rate=stat.value==="critical_rate";
    hint.textContent=rate?"按百分比填写，0.4 代表 0.4%。":big?"填写实际整数，范围 1 至 999。":"力量、灵巧等六维属性填 1 至 3。";
    value.placeholder=rate?"百分比":"整数";
    err.textContent="";
  }
  stat.onchange=state.onchange=refresh;refresh();
  const cancel=el("button","取消"),apply=el("button","应用到此孔");
  cancel.type="button";cancel.onclick=()=>doc.close();
  apply.type="submit";apply.className="primary";
  const buttons=el("div");buttons.append(cancel,apply);form.append(hint,err,buttons);
  form.onsubmit=e=>{
    e.preventDefault();
    const next={...old,state:state.value};
    setValue(next,"stat",stat.value||null);
    setValue(next,"value",value.value===""?null:value.valueAsNumber);
    if(!validGem(next)){err.textContent="请核对属性和数值。未确认的孔可留空并选待核。";return}
    if(!copies(item).includes(row)||row.quantity!==1||(row.count_status??"exact")!=="exact"){
      err.textContent="库存已变化，请取消并重新选择实物。";return;
    }
    (row.options??=[])[pos]=next;
    doc.close();change();render();
    document.getElementById(ref+"-"+pos)?.focus({preventScroll:true});
  };
  doc.onclose=()=>doc.remove();
  doc.append(form);document.body.append(doc);doc.showModal();
}
function socketStrip(item,row,ref){
  const line=el("div");
  line.className="socket-strip";
  if(!gemGroups.has(item.group))return line;
  if(!row||!row.quantity&&!row.options?.length)return line;
  const single=(row.count_status??"exact")==="exact"&&row.quantity===1;
  const gems=row.options||[];
  for(let i=0;i<Math.max(3,gems.length);i++){
    const gem=gems[i],editable=single&&i<=gems.length;
    const label=gemText(gem),node=el(editable?"button":"span",label);
    if(editable){
      node.type="button";node.id=ref+"-"+i;
      node.setAttribute("aria-label",[item.name,attributes(item.raw,row),"第 "+(i+1)+" 孔",label].join(" "));
      node.onclick=()=>editGem(item,row,ref,i);
    }
    if(gem?.state==="open")node.className="filled";
    line.append(node);
  }
  if(!single&&row.quantity)line.append(el("small","请先按件登记"));
  return line;
}
function rollLabel(effect){
  if(effect.type==="PassiveSkill"&&!effect.condition)return effect.skill?.desc;
  const roles={"IsAttacker()":"攻击手","IsBreaker()":"破盾手","IsBlaster()":"破坏手","IsHealer()":"治疗","IsDefender()":"防御","IsBuffer()":"增益","IsDebuffer()":"减益"};
  const stat={Power:"力量",Dexterity:"灵巧",Toughness:"体力",Spirit:"精神",Wisdom:"智力",Luck:"运气",Dp:"DP",Hp:"HP",Sp:"SP"}[effect.type];
  const val=effect.value?.[0];
  if(!stat||!Number.isFinite(val)||!["RealNumber","Addition"].includes(effect.value_type))return;
  if(effect.condition&&!Object.hasOwn(roles,effect.condition))return;
  return (effect.condition?roles[effect.condition]+" · ":"")+stat+" +"+val;
}
function tune(item,row,ref){
  const groups=item.raw.rng_eff||[],f=el("form"),doc=el("dialog"),inputs=[];
  doc.className="gear-dialog";
  doc.setAttribute("aria-label","核对单件属性");
  f.append(el("h2",item.name),el("p","只更改这件装备。孔位单独保存。"));
  const soul=item.group==="soul",current=row.rolls||[];
  if(soul){
    const rank=el("select");inputs.push(rank);
    rank.append(opt("","未填"),...[0,1,2,3,4,5].map(n=>opt(n,"Lv."+n)));
    rank.value=row.soul_level??"";
    field(f,"魂等级",rank);
  }else{
    for(const [i,values] of groups.entries()){
      const entry=el("select"),labels=values.map(rollLabel);
      if(!labels.length||!labels.every(s=>typeof s==="string"&&s.trim())||new Set(labels).size!==labels.length){
        notify("这件装备的词条无法完整区分，请核对原表。",true);
        return;
      }
      entry.append(opt("","请选择"),...labels.map((v,n)=>opt(n,v)));
      entry.value=current[i]??"";
      entry.required=true;
      field(f,"词条 "+(i+1),entry);
      if(labels.some(v=>v.length>16)){
        const note=el("p");
        entry.onchange=()=>{note.textContent=labels[entry.selectedIndex-1]||""};
        entry.onchange();f.append(note);
      }
      inputs.push(entry);
    }
  }
  const cancel=el("button","取消"),apply=el("button","应用到此件"),actions=el("div"),err=el("p");
  err.className="error";err.setAttribute("role","alert");
  cancel.type="button";cancel.onclick=()=>doc.close();apply.type="submit";apply.className="primary";
  actions.append(cancel,apply);f.append(err,actions);
  f.onsubmit=event=>{
    event.preventDefault();
    if(!copies(item).includes(row)||row.quantity!==1||(row.count_status??"exact")!=="exact"){
      err.textContent="库存已变化，请取消并重新选择实物。";return;
    }
    if(soul)setValue(row,"soul_level",inputs[0].value===""?null:Number(inputs[0].value));
    else row.rolls=inputs.map(input=>Number(input.value));
    doc.close();change();render();$(ref+"-tune")?.focus({preventScroll:true});
  };
  doc.onclose=()=>doc.remove();
  doc.append(f);document.body.append(doc);doc.showModal();
}
function rowItem(item){
  const instances=copies(item),body=document.createDocumentFragment();
  const list=$("own").checked?instances.filter(x=>x.quantity>0||x.count_status==="unknown"):instances;
  for(const original of list.length?list:[null]){
    const tr=el("tr");
    let row=original;
    const itemCell=cell(tr,el("strong",item.name));
    if(!$("group").value)itemCell.append(el("small",groups[item.group]));
    const base=cell(tr,el("div")),gems=cell(tr,el("div"));
    function detail(){
      const ref=row&&gemGroups.has(item.group)?item.group+"/"+(account.equipment[item.group].indexOf(row)+1):"";
      tr.dataset.ref=ref;
      const stats=attributes(item.raw,row||{item_id:item.id}).split("　").filter(Boolean);
      base.replaceChildren(...stats.map(v=>el("span",v)));
      if(ref&&row.quantity===1&&(row.count_status??"exact")==="exact"&&(item.group==="soul"||item.raw.rng_eff?.length)){
        const edit=el("button",item.group==="soul"?"改等级":"改词条");
        edit.type="button";edit.id=ref+"-tune";edit.className="tune";
        edit.setAttribute("aria-label",edit.textContent+" "+item.name+" "+stats.join(" "));
        edit.onclick=()=>tune(item,row,ref);
        base.append(edit);
      }
      gems.replaceChildren(socketStrip(item,row,ref));
    }
    detail();
    const exact=(row?.count_status??"exact")==="exact";
    const individual=row&&(instances.length>1||row.options?.length||row.rolls?.length||row.soul_level!=null);
    if(!exact||individual&&row.quantity>1){
      const display=row.count_status==="unknown"?"待核":(row.count_status==="at_least"?"≥ ":"")+row.quantity;
      cell(tr,el("span",display));
    }else if(individual){
      const label=el("label"),tick=el("input");
      label.className="included";
      tick.type="checkbox";tick.checked=!!row.quantity;
      tick.setAttribute("aria-label",["持有",item.name,attributes(item.raw,row),...(row.options||[]).map(gemText)].join(" "));
      label.append(tick,"持有");
      tr.classList.toggle("excluded",!tick.checked);
      tick.onchange=()=>{
        row.quantity=tick.checked?1:0;
        change();
        if(!tick.checked&&$("own").checked)render();
        else{tr.classList.toggle("excluded",!tick.checked);detail()}
      };
      cell(tr,label);
    }else{
      cell(tr,number(item.name+" 数量",row?.quantity??0,0,99999,v=>{
        if(!row){
          row={item_id:item.id,quantity:0};
          (account.equipment[item.group]??=[]).push(row);
        }
        row.quantity=v??0;
        detail();
      }));
    }
    body.append(tr);
  }
  return body;
}
function render(){
  if(page==="squad")return;
  const q=$("find").value.trim().toLowerCase(),cat=$("group").value,own=$("own").checked;
  const people=page==="cards";
  const rows=(people?cards:gear).filter(c=>
    (!cat||c.group===cat)&&(!q||c.search.includes(q))&&(!own||(people?account.styles[c.id]?.owned:copies(c).some(x=>x.quantity>0||x.count_status==="unknown"))));
  const container=$(people?"list":"items");
  container.replaceChildren(...rows.map(people?rowCard:rowItem));
  $("matches").textContent=(rows.length?container.childElementCount:0)+" 条";
  if(!rows.length){
    const tr=el("tr");
    cell(tr,el("p",people?"换个关键词或选择全部部队。":"没有匹配的装备，请确认已选择相应原表。")).colSpan=people?6:4;
    container.append(tr);
  }
  if(people&&!rows.some(c=>c.id===selected)){
    selected=null;
    $("detail").replaceChildren(el("h2","角色养成"),el("p","点角色名，填写等级和解锁情况。"));
  }
}
function tab(name){
  const people=name==="cards";
  page=name;
  for(const btn of document.querySelectorAll("[data-tab]")){
    const active=btn.dataset.tab===name;
    btn.setAttribute("aria-pressed",String(active));
    $(btn.dataset.tab).hidden=!active;
  }
  $("filter").hidden=name==="squad";
  $("find").value="";
  $("find").placeholder=people?"搜索角色、风格或技能":"搜索装备名称";
  $("own").checked=name==="gear"&&gear.some(c=>copies(c).some(x=>x.quantity>0));
  $("group").replaceChildren(opt("",people?"全部部队":"全部类别"));
  const categories=new Set((people?cards:gear).map(c=>c.group));
  for(const k of (people?categories:Object.keys(groups).filter(k=>categories.has(k))))$("group").append(opt(k,people?k:groups[k]));
  $("levels").replaceChildren();
  for(const team of ["30G","31B","31C","31F"]){
    field($("levels"),team,select(team,[[1,"Lv.1"],[2,"Lv.2"],[3,"Lv.3"]],account.squad_sync[team],
      v=>setValue(account.squad_sync,team,v?Number(v):null)));
  }
  count();
  render();
}
function inventory(t,save=account){
  const rows=[];
  for(const [file,slot] of [["boosters","module"],["chips","chip"],["accessories",null]]){
    for(const v of t[file]||[]){
      if(!keyOK(v.label))throw Error("装备标识不合法");
      const kind=slot||v.label.split(".")[1]?.match(/^(Ring|Earring|Necklace|Bracelet|C?Orb|Soul|Charm)/)?.[0].toLowerCase();
      const group=kind==="corb"?"orb":kind;
      if(!group||!Object.hasOwn(groups,group))continue;
      const [groupKey,nameKey]={
        boosters:["seraphbooster","boostername"],
        chips:["seraphsphere","spherename"],
        accessories:["accessory","name"]
      }[file];
      const oldKey=({boosters:"booster",chips:"chip",accessories:"accessory"})[file];
      const name=t.zhTW?.[groupKey]?.[nameKey]?.[v.label]||t.zhTW?.[oldKey]?.name?.[v.label]||v.name;
      function add(id,title){
        rows.push({group,id,raw:v,name:title,search:[id,title,v.name].join(" ").toLowerCase()});
      }
      if(group!=="charm"){add(v.label,name);continue}
      const fixed=v.effects||[],variants=v.rng_eff||[];
      if(variants.length?(variants.length!==1||fixed.length):fixed.length!==1)throw Error("吊饰词条结构未知");
      const choices=variants[0]||fixed,used=new Set();
      const types=["Power","Dexterity","Toughness","Spirit","Wisdom","Luck"];
      if(!choices.length)throw Error("吊饰缺少属性");
      for(const effect of choices){
        const amount=effect.value?.[0];
        if(!types.includes(effect.type)||effect.type!==choices[0].type||effect.condition||
           effect.value_type!=="RealNumber"||!Number.isInteger(amount)||amount<0||used.has(amount))throw Error("吊饰属性或数值未知");
        used.add(amount);
        add(v.label+"@"+amount,name+" ＋"+amount);
      }
      if((save.equipment.charm||[]).some(i=>i.item_id===v.label))add(v.label,name+"（未分属性值）");
    }
  }
  return rows;
}
function shape(t){
  if(!Array.isArray(t.styles)||!t.styles.length)throw Error("请选择 styles.json");
  const unique=new Set();
  return t.styles.map(r=>{
    if(!keyOK(r.label)||!keyOK(r.chara_label)||unique.has(r.label)||!Object.hasOwn(caps,r.tier)||!Array.isArray(r.skills))throw Error("风格表格式不匹配或有重复");
    unique.add(r.label);
    const c=r.chara_label,zh=t.zhTW?.character;
    const name=["lastname","middlename","firstname"].map(x=>zh?.[x]?.[c]||"").join("")||r.chara.split("—")[0].trim();
    const style=t.zhTW?.card?.name?.[r.label]||r.name;
    const search=[c,name,r.label,style,r.chara,r.name,r.role,r.team,...r.elements,...r.skills.flatMap(s=>[s.label,s.name,t.zhTW?.skill?.name?.[s.label]])].join(" ").toLowerCase();
    return {id:r.label,char:c,team:r.team,group:r.team,name,tier:r.tier,style,search,raw:r};
  });
}
// Preserve the original section order and omissions: proposals bind the serialized save.
const missingSections=new WeakMap();
function exportAccount(){
  const result={...account};
  for(const key of missingSections.get(account)||[]){
    if(!Object.keys(result[key]).length)delete result[key];
  }
  return result;
}
function checkAccount(x,available){
  if(!x?.styles||Array.isArray(x.styles)||Object.keys(x).some(k=>!Object.hasOwn(fresh(),k)))throw Error("请选择 HBR Planner 的账号文件");
  const data={...x},missing=[];
  for(const k of Object.keys(fresh())){
    if(!Object.hasOwn(data,k)){data[k]={};missing.push(k)}
    const part=data[k];
    if(!part||typeof part!=="object"||Array.isArray(part))throw Error("存档字段错误");
    for(const id of Object.keys(part)){
      if(!id.split("|").every(keyOK))throw Error("存档标识不合法");
    }
  }
  for(const [id,r] of Object.entries(data.styles)){
    if(typeof r.owned!=="boolean")throw Error("持有信息无效");
    if("latent_nodes" in r&&"latent_levels" in r)throw Error("潜能输入单位冲突");
    for(const key of ["latent_nodes","latent_levels"]){
      if(!(key in r))continue;
      if(!r[key]||typeof r[key]!=="object"||Array.isArray(r[key])||
        Object.entries(r[key]).some(([k,n])=>!["str","dex","con","spr","wis","luk"].includes(k)||
        !Number.isInteger(n)||n<0||n>(key==="latent_nodes"?15:100)))throw Error("请核对潜能数值");
    }
    if(available.length&&!available.some(v=>v.id===id))throw Error("存档包含资料表中没有的风格");
  }
  for(const [key,flag] of Object.entries(data.orb_activation)){
    if(key.split("|").length!==2||!(flag===null||typeof flag==="boolean"))throw Error("请核对宝玉技能");
  }
  for(const [key,list] of Object.entries(data.equipment)){
    if(!Object.hasOwn(groups,key)||!Array.isArray(list)||list.some(v=>!keyOK(v.item_id)||!Number.isInteger(v.quantity)||v.quantity<0||v.quantity>99999))throw Error("装备数据不合法");
    for(const row of list){
      if("options" in row&&(!Array.isArray(row.options)||!row.options.every(g=>validGem(g,true))))throw Error("请核对开孔属性和数值");
      if("rolls" in row&&(!Array.isArray(row.rolls)||!row.rolls.every(n=>Number.isInteger(n)&&n>=0&&n<=999)))throw Error("请核对装备词条编号");
    }
  }
  missingSections.set(data,missing);
  return data;
}
async function read(file){
  if(!file||file.size>48*1024*1024)throw Error("请选择 48 MB 内的 JSON");
  return JSON.parse(await file.text());
}
let sourceMode="blank", generation=0;
function setOrigin(mode){
  sourceMode=mode;
  $("origin").textContent=mode==="starter"?"示例副本":mode==="personal"?"导入的存档":"新存档";
  $("origin").hidden=false;
  $("context").textContent=mode==="starter"?
    "这是第 108 期的示例库存。请核对角色、装备和部队等级。两枚深渊戒指有一孔待核。":
    "只在当前页面编辑。导出后请另存新文件，原档会保留。";
  $("reset").hidden=mode!=="starter";
  $("onboard").hidden=true;$("tools").hidden=false;
  $("instructions").hidden=!!cards.length;
  const visible=new Set(gear.map(i=>i.id));
  const unseen=Object.values(account.equipment).flat().filter(item=>
    (item.quantity||item.count_status==="unknown")&&!visible.has(item.item_id)).length;
  $("missing").textContent=cards.length&&unseen?
    "还有 "+unseen+" 条装备记录缺少对应资料，导出会保留。请补选饰品、增幅器和芯片表。":"";
  $("book").hidden=!cards.length;
  $("question").value=mode==="starter"?
    "请先问我想试排第 108 期示例，还是要用我改好的个人存档。核对存档后，按日服第 108 期后半 EX、180 万目标，列出配装和前后排每动的操作，用项目工具独立复算。":
    "请用我确认的 local/my-account.json 和本机资料，排日服第 108 期后半 EX，目标 180 万。按六个站位写清每动，列出配装、技能、目标和 OD 时机，用项目工具复算。";
}
function replaceSave(next,mode){
  const items=inventory(tables,next);
  if(dirty&&!confirm("当前有未导出的修改。放弃这些修改并切换存档？"))return;
  account=next;gear=items;selected=null;dirty=false;
  setOrigin(mode);
  tab("cards");
  notify(cards.length?"已载入。修改后请点「导出账号」。":"已读入存档。现在请选择 local/jp 中的资料表。");
}
$("source").onchange=async event=>{
  const id=++generation;
  try{
    const incoming={};
    for(const f of Array.from(event.target.files)){
      if(!/^(styles|zhTW|accessories|boosters|chips)\.json$/.test(f.name))continue;
      incoming[f.name.slice(0,-5)]=await read(f);
    }
    if(id!==generation)return;
    if(!Object.keys(incoming).length)throw Error("请从日服资料目录选择 JSON。");
    const next={...tables,...incoming};
    const newCards=shape(next),newGear=inventory(next);
    checkAccount(account,newCards);
    tables=next;cards=newCards;gear=newGear;
    selected=null;
    setOrigin(sourceMode);
    tab("cards");
    notify("已加载 "+cards.length+" 个风格。点角色名核对养成，未填项保留为未知。");
  }catch(e){if(id===generation)notify("未导入。"+e.message,true)}
  finally{event.target.value=""}
};
async function importSave(event){
  const id=++generation;
  try{
    const raw=await read(event.target.files[0]);
    if(id!==generation)return;
    const next=checkAccount(raw,cards);
    replaceSave(next,event.target.id==="example"?"starter":"personal");
  }catch(e){if(id===generation)notify("未导入。"+e.message,true)}
  finally{event.target.value=""}
}
$("input").onchange=$("example").onchange=importSave;
$("tables").onclick=$("empty").onclick=()=>$("source").click();
$("restore").onclick=$("resume").onclick=()=>$("input").click();
$("sample").onclick=()=>$("example").click();
$("reset").onclick=()=>{
  if(!dirty&&!confirm("从空白开始？将移除当前页的示例持有，保留资料表和原文件。"))return;
  generation++;
  replaceSave(fresh(),"blank");
};
$("save").onclick=()=>{
  const data=JSON.stringify(exportAccount(),null,2)+"\n";
  const url=URL.createObjectURL(new Blob([data],{type:"application/json"}));
  const link=el("a");link.href=url;link.download=sourceMode==="personal"?"account.json":"my-account.json";
  link.click();setTimeout(()=>URL.revokeObjectURL(url),10000);
  dirty=false;
  notify("已请求下载 "+link.download+"。请确认文件已保存，再关闭页面。");
};
$("find").oninput=$("group").onchange=$("own").onchange=render;
document.querySelectorAll("[data-tab]").forEach(btn=>btn.onclick=()=>tab(btn.dataset.tab));
$("selectAll").onclick=()=>{$("question").focus();$("question").select()};
window.addEventListener("beforeunload",e=>{if(dirty){e.preventDefault();e.returnValue=true}});
const initial=$("initial");
if(initial){
  try{
    const seed=JSON.parse(initial.textContent);
    const options=shape(seed.tables);
    const snapshot=checkAccount(seed.account,options);
    const items=inventory(seed.tables,snapshot);
    tables=seed.tables;cards=options;account=snapshot;gear=items;
    setOrigin(seed.mode||"personal");
    tab("cards");
    notify("点角色名核对养成与宝玉，修改后请点「导出账号」。");
  }catch(e){notify("未载入副本。"+e.message,true)}
  initial.remove();
}

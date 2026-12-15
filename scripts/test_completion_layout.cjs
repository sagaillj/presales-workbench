const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const html=fs.readFileSync(path.join(__dirname,'../app/index.html'),'utf8');
const completionModule={module:{exports:{}}};vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../app/completion.js'),'utf8'),completionModule);const {completionHidden}=completionModule.module.exports;require('../app/card-order.js');
test('internal pending completion immediately changes the highlighted card and Undo restores order',()=>{
 const start=html.indexOf('function renderLane('),end=html.indexOf('function renderExternal(',start),root={};let pending=[];
 const c=vm.createContext({data:{progress:{tasks:{}}},completionHidden,completions:{items:()=>pending},WorkbenchOrder:globalThis.WorkbenchOrder,internalItems:()=>[{task_id:'first'},{task_id:'second'}],$:()=>root,focusCard:i=>'<focus>'+i.task_id+'</focus>',nextRow:i=>'<next>'+i.task_id+'</next>',orderBar:()=>'',restState:()=>''});
 vm.runInContext(html.slice(start,end),c);c.renderLane('internal');assert.match(root.innerHTML,/<focus>first/);
 pending=[{taskIds:['first']}];c.renderLane('internal');assert.match(root.innerHTML,/<focus>second/);assert.ok(!root.innerHTML.includes('first'));
 pending=[];c.renderLane('internal');assert.match(root.innerHTML,/<focus>first/);
});
test('pending promotion retains a removed card’s unsaved note for Undo',()=>{
 let pending=[],renders=0;const nodes=new Map([['draft-first',{id:'draft-first',value:'My unsaved note',defaultValue:''}]]);
 const c=vm.createContext({data:{},Map,completions:{items:()=>pending},document:{querySelectorAll:selector=>selector==='textarea[id]'?[...nodes.values()]:[],getElementById:id=>nodes.get(id)},renderExternal:()=>{renders++;nodes.clear();if(!pending.length)nodes.set('draft-first',{id:'draft-first',value:'',defaultValue:''})},renderLane:()=>{},paintCompletions:()=>{}});
 vm.runInContext(html.split('\n').filter(l=>l.startsWith('let completionViewState=')||l.startsWith('function refreshCompletionCards(')).join('\n'),c);
 pending=[{id:'first',taskIds:['first']}];c.refreshCompletionCards();assert.equal(nodes.has('draft-first'),false);
 c.refreshCompletionCards();assert.equal(renders,1,'saving-phase notification does not rebuild the form');
 pending=[];c.refreshCompletionCards();assert.equal(nodes.get('draft-first').value,'My unsaved note');
});

test('an empty lane retains Completed and Reopen without overriding responsive drawer layout',()=>{
 const nodes=new Map(),workspace={dataset:{sidebar:'closed'},className:'workspace resting'};
 const node=id=>{if(!nodes.has(id))nodes.set(id,{hidden:true,attrs:{},setAttribute(k,v){this.attrs[k]=v}});return nodes.get(id)};
 const c=vm.createContext({data:{},document:{querySelector:()=>workspace,getElementById:node},$:selector=>selector==='.workspace'?workspace:node(selector.slice(1)),localStorage:{setItem(){}},completedItems:()=>[{id:'orientation-done',title:'Explore Workbench',reopenable:true}],esc:String,readableProse:String,dealRecordBlock:()=>'',handoffButtons:()=>''});
 vm.runInContext(html.split('\n').filter(l=>/^function (setSidebar|selectTimeline|renderCompleted)\(/.test(l)).join('\n'),c);
 c.setSidebar(true);c.selectTimeline('completed');c.renderCompleted();
 assert.equal(workspace.dataset.sidebar,'open');assert.equal(workspace.className,'workspace resting');
 assert.equal(node('completed-panel').hidden,false);assert.match(node('completed-actions').innerHTML,/data-reopen="orientation-done"/);
 // Empty-state art must not override the drawer's explicit state. Otherwise the
 // DOM above is correct but its ancestor is display:none and Reopen is unreachable.
 const inlineCSS=[...html.matchAll(/<style[^>]*>([\s\S]*?)<\/style>/g)].map(m=>m[1]).join('\n');
 assert.doesNotMatch(inlineCSS,/\.workspace\.resting[^{}]*\{[^{}]*(?:display\s*:\s*none|grid-template-columns)/);
 const drawerCSS=fs.readFileSync(path.join(__dirname,'../app/header-variants.css'),'utf8');
 assert.match(drawerCSS,/\.workspace\[data-sidebar=closed\]>\.feed\{display:none\}/);
 assert.match(drawerCSS,/@media\(max-width:850px\)[^{]*\{[^]*?\.workspace\{grid-template-columns:minmax\(0,1fr\)\}/);
});

test('Your day reveals on explicit browser open without jumping on restore or close',()=>{
 const workspace={dataset:{}},listeners={},attrs={},reveals=[];
 let stored='open';
 const nodes={
  'sidebar-toggle':{setAttribute(k,v){attrs[k]=v},addEventListener(event,fn){listeners.toggle=fn}},
  'sidebar-close':{addEventListener(event,fn){listeners.close=fn}},
  'day-sidebar':{scrollIntoView(options){reveals.push(options.block)}}
 };
 const c=vm.createContext({document:{querySelector:()=>workspace,getElementById:id=>nodes[id],body:{classList:{contains:()=>false}},documentElement:{dataset:{}}},localStorage:{getItem:()=>stored,setItem(k,v){stored=v}}});
 const restore="setSidebar(localStorage.getItem('workbench-sidebar')==='open');";
 vm.runInContext(html.slice(html.indexOf('function setSidebar('),html.indexOf(restore)+restore.length),c);
 assert.equal(attrs['aria-expanded'],'true');
 assert.equal(nodes['day-sidebar'].hidden,false);
 assert.deepEqual(reveals,[],'restoring a saved open state must preserve reading position');
 listeners.close();
 assert.equal(stored,'closed');
 assert.equal(nodes['day-sidebar'].hidden,true);
 listeners.toggle();
 assert.deepEqual(reveals,['nearest']);
 listeners.toggle();
 assert.equal(attrs['aria-expanded'],'false');
 assert.deepEqual(reveals,['nearest'],'closing must not jump');
});

test('desktop IC and manager share a tray anchor and reveal chat without scrolling a fixed tray',()=>{
 const preload=fs.readFileSync(path.join(__dirname,'../desktop/preload.cjs'),'utf8');
 const navigation=fs.readFileSync(path.join(__dirname,'../app/workbench-navigation.css'),'utf8');
 const chat=fs.readFileSync(path.join(__dirname,'../desktop/ask.css'),'utf8');
 for(const role of ['ic','manager']){
  const element=()=>({value:'',children:[],append(...nodes){this.children.push(...nodes)},classList:{add(){}},
   dataset:{},style:{setProperty(){}},setAttribute(){},addEventListener(){},toggleAttribute(){}});
  const utility=element(),day=element(),header={after(row){this.row=row},getBoundingClientRect:()=>({left:90})};
  const notice={after(row){this.row=row},parentElement:header.parentElement={}};
  const nodes={'sidebar-toggle':{closest:()=>utility},[role==='ic'?'day-sidebar':'manager-schedule']:day};
  if(role==='ic')nodes['nightly-review-notice']=notice;
  const document={body:element(),createElement:element,getElementById:id=>nodes[id],
   querySelector:selector=>selector==='.compact-header'?header:role==='ic'?element():null};
  const Observer=class{observe(){}};
  const context=vm.createContext({document,window:element(),require:()=>({}),MutationObserver:Observer,
   ResizeObserver:Observer,matchMedia:()=>({matches:false,addEventListener(){}}),getComputedStyle:node=>node.style});
  vm.runInContext(preload+'\nmountSidebarControls()',context);
  const anchor=role==='ic'?notice:header;
  const [sheet,schedule]=anchor.row.children;
  assert.equal(anchor.row.className,'wb-desktop-trays');
  assert.equal(schedule,day);
  assert.equal(sheet.id,'workbench-ask-sidebar');
  const reveals=[];
  sheet.show=()=>{sheet.open=true};
  sheet.scrollIntoView=options=>reveals.push(options.block);
  sheet.style.position='absolute';
  context.showPanel();
  sheet.style.position='fixed';
  context.showPanel();
  assert.deepEqual(reveals,['nearest']);
 }
 assert.match(navigation,/\.wb-desktop-trays\{[^}]*position:relative/);
 assert.match(navigation,/#day-sidebar,\s*\.wb-desktop-dock dialog\.manager-schedule\{\s*position:absolute;inset:0 0 auto auto/);
 assert.match(navigation,/\.wb-desktop-trays>.*#day-sidebar:not\(\[hidden\]\).*\n\s*>:is\(\.workspace,#view,\.manager-scope\)\{margin-inline-end:/);
 assert.match(navigation,/\.workspace\[data-sidebar=open\]>\.work-column\{grid-column:1;grid-row:1/);
 assert.match(navigation,/\.wb-desktop-dock dialog\.wb-ask-sheet\{[^}]*height:min\(460px,calc\(100dvh/);
 assert.match(chat,/\.wb-ask-composer\{[^}]*grid-template-columns:minmax\(0,1fr\)/);
});

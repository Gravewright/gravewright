// Compendium previews interpret document structure, never a game's rules.
const object=value=>value&&typeof value==='object'&&!Array.isArray(value);
const list=value=>Array.isArray(value)?value:[];

export function compendiumDocument(raw,{gm=false}={}){
  const document=raw?.kind&&object(raw.data)?raw.data:raw;
  const data=object(document?.data)?document.data:object(document)?document:{};
  const sections=[];
  for(const [key,label] of [['description','Description'],['bio','Description'],['summary','Description'],['notes','Notes'],['benefits','Contents']]){
    if(data[key])sections.push({label,content:data[key]});
  }
  if(!sections.length&&(document?.content_markdown||document?.content))sections.push({label:'Description',content:document.content_markdown||document.content});
  for(const section of list(data.sections).slice(0,64)){
    if(!object(section)||!gm&&section.audience==='gm'||!section.content)continue;
    sections.push({title:typeof section.title==='string'?section.title:typeof section.name==='string'?section.name:'',label:'Contents',content:section.content});
  }
  const facts=[];
  for(const [key,label] of [['quantity','Quantity'],['weight','Weight'],['cost','Cost'],['source','Source']]){
    const value=data[key];if((typeof value==='string'&&value.trim()||typeof value==='number'&&Number.isFinite(value)))facts.push({label,value:String(value).slice(0,500)});
  }
  return {sections,facts};
}

/** A bounded, inert reader for plain Markdown and native rich-text documents. */
export function renderCompendiumContent(doc,value,{gm=false,budget=200000,maxNodes=2500}={}){
  const root=doc.createElement('div');root.className='gw-compendium-preview__text';
  let remaining=Math.max(0,budget),count=0,visited=0,truncated=false;
  const alive=()=>remaining>0&&count<maxNodes&&visited<maxNodes*2;
  function node(tag,text){
    if(!alive()){truncated=true;return null;}
    count++;const element=doc.createElement(tag);
    if(text!==undefined){const source=String(text);element.textContent=source.slice(0,remaining);if(source.length>remaining)truncated=true;remaining-=element.textContent.length;}
    return element;
  }
  function append(parent,tag,text){const child=node(tag,text);if(child)parent.append(child);return child;}
  function inline(source,parent){
    const value=String(source).slice(0,remaining);
    if(value.length<String(source).length)truncated=true;
    // Links and raw HTML stay inert text. Only simple emphasis/code is styled.
    const pattern=/(\*\*([^*\n]+)\*\*|`([^`\n]+)`|\*([^*\n]+)\*)/g;let cursor=0,match;
    while(alive()&&(match=pattern.exec(value))){
      if(match.index>cursor)append(parent,'span',value.slice(cursor,match.index));
      append(parent,match[2]?'strong':match[3]?'code':'em',match[2]||match[3]||match[4]);cursor=pattern.lastIndex;
    }
    if(cursor<value.length)append(parent,'span',value.slice(cursor));
  }
  function markdown(source,parent){
    const input=source.slice(0,remaining);if(input.length<source.length)truncated=true;
    const lines=input.split('\n');let paragraph=[],listNode,listTag;
    const flush=()=>{if(paragraph.length){const p=append(parent,'p');if(p)inline(paragraph.join('\n'),p);paragraph=[];}};
    for(let i=0;i<lines.length&&alive();i++){
      const line=lines[i],heading=line.match(/^(#{1,6})\s+(.+)$/),bullet=line.match(/^\s*([-*]|\d+\.)\s+(.+)$/);
      if(!line.trim()){flush();listNode=null;}
      else if(heading){flush();listNode=null;const h=append(parent,`h${Math.max(2,heading[1].length)}`);if(h)inline(heading[2],h);}
      else if(bullet){flush();const tag=/\d/.test(bullet[1])?'ol':'ul';if(!listNode||listTag!==tag){listNode=append(parent,tag);listTag=tag;}const li=listNode&&append(listNode,'li');if(li)inline(bullet[2],li);}
      else{listNode=null;paragraph.push(line);}
      if(i===lines.length-1)flush();
      else if(!alive())truncated=true;
    }
  }
  function rich(value,parent,depth=0){
    if(value==null)return;
    if(!alive()||depth>24){truncated=true;return;}visited++;
    if(typeof value==='string'){markdown(value,parent);return;}
    if(Array.isArray(value)){for(const child of value){if(!alive()){truncated=true;break;}rich(child,parent,depth+1);}return;}
    if(!object(value)||!gm&&(value.attrs?.visibility==='gm'||value.type==='gwCallout'))return;
    if(value.type==='text'){
      if(typeof value.text!=='string')return;
      let target=parent;
      for(const mark of list(value.marks).slice(0,6)){
        const tag={bold:'strong',italic:'em',underline:'u',strike:'s',code:'code'}[mark?.type];
        if(tag){const wrapper=append(target,tag);if(wrapper)target=wrapper;}
      }
      append(target,'span',value.text);return;
    }
    if(!value.type&&object(value.doc)){rich(value.doc,parent,depth+1);return;}
    if(value.type==='doc'){rich(value.content,parent,depth+1);return;}
    const tag=value.type==='heading'?`h${Math.max(2,Math.min(6,Number(value.attrs?.level)||2))}`:
      {paragraph:'p',bulletList:'ul',orderedList:'ol',listItem:'li',blockquote:'blockquote',table:'table',tableRow:'tr',tableCell:'td',tableHeader:'th',codeBlock:'pre',hardBreak:'br',horizontalRule:'hr',gwCallout:'aside'}[value.type];
    if(!tag)return;
    const target=append(parent,tag);if(!target)return;
    if(value.type==='gwCallout'&&typeof value.attrs?.title==='string')append(target,'strong',value.attrs.title);
    rich(value.content,target,depth+1);
  }
  rich(value,root);root.dataset.truncated=String(truncated);root.dataset.nodeCount=String(count);return root;
}

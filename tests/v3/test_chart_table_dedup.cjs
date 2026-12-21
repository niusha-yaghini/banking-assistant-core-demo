const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const path=require('node:path');
const src=fs.readFileSync(path.join(__dirname,'../../static/v3/playground.js'),'utf8');
const context=vm.createContext({});
vm.runInContext(src.slice(src.indexOf('function jalaliDate('),src.indexOf('function renderList('))+src.slice(src.indexOf('function chartHasExplicitTable('),src.indexOf('// M09: render only')),context);
const match=context.chartHasExplicitTable;
const chart={type:'chart',x_label:'حساب',y_label:'مجموع برداشت‌ها (ریال)',points:[{label:'حساب اصلی',value:'۳۹٬۰۰۰٬۰۰۰ ریال'}]};
const table={type:'table',headers:['حساب','مجموع برداشت‌ها'],rows:[['حساب اصلی','۳۹٬۰۰۰٬۰۰۰ ریال']]};
assert.equal(match([chart,table],0),true);
assert.equal(match([table,chart],1),true);
assert.equal(match([chart],0),false);
assert.equal(match([chart,{...table,rows:[['حساب اصلی','۴۰٬۰۰۰٬۰۰۰ ریال']]}],0),false);
assert.equal(match([chart,{type:'text',content:'بازه دیگر'},table],0),false);
assert.equal(match([chart,{...table,headers:['حساب','مجموع واریزها']}],0),false);
assert.equal(match([chart,{...table,rows:[...table.rows,['حساب دوم','داده کافی نیست']]}],0),true);
for(const metric of ['برداشت‌ها','واریزها']){
 const c={...chart,x_label:'ماه',y_label:`مجموع ${metric} (ریال)`};
 const t={...table,headers:['ماه / بازه',`مجموع ${metric}`,'پوشش زمانی'],rows:[['حساب اصلی','۳۹٬۰۰۰٬۰۰۰ ریال','نمونه محدود']]};
 assert.equal(match([c,t],0),true);
}
assert.equal(match([{...chart,points:[...chart.points,...chart.points]},table],0),false);
console.log('10 regression assertions passed');

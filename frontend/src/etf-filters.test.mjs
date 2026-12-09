import test from 'node:test';import assert from 'node:assert/strict';
import {ETF_PRESETS,matchesEtfFilters,restoreEtfFilters} from './etf-filters.ts';
const item={special:false,trend:'均線交錯',breakout20:false,turnover20:20e6,volatility20:.3,drawdown60:-.15};
test('ETF defaults use million-TWD and percent units; strict excludes while loose includes',()=>{assert.equal(matchesEtfFilters(item,ETF_PRESETS.default.values),true);assert.equal(matchesEtfFilters(item,ETF_PRESETS.strict.values),false);assert.equal(matchesEtfFilters(item,ETF_PRESETS.loose.values),true);assert.equal(matchesEtfFilters({...item,turnover20:9e6},ETF_PRESETS.default.values),false);assert.equal(matchesEtfFilters({...item,drawdown60:-.21},ETF_PRESETS.default.values),false)});
test('a bounded missing metric fails; blank means unrestricted; leverage flags stay excluded',()=>{assert.equal(matchesEtfFilters({...item,volatility20:null},ETF_PRESETS.default.values),false);assert.equal(matchesEtfFilters({...item,volatility20:null},{...ETF_PRESETS.default.values,maxVolatility:''}),true);assert.equal(matchesEtfFilters({...item,special:true},ETF_PRESETS.loose.values),false)});
test('invalid saved filters recover to default; custom persists without claiming a preset',()=>{assert.equal(restoreEtfFilters('{oops').profile,'default');const values={...ETF_PRESETS.default.values,minTurnover:'17'};assert.deepEqual(restoreEtfFilters(JSON.stringify({version:1,values})),{profile:'custom',values});assert.equal(restoreEtfFilters(JSON.stringify({version:1,values:{...values,maxDrawdown:'101'}})).profile,'default')});
test('0050-like volatile ETF remains identifiable with exact rejection reasons; clearing gates restores it',async()=>{
 const {etfFilterReasons}=await import('./etf-filters.ts');
 const etf={...item,turnover20:18348383428.5,volatility20:.6618699689460745,drawdown60:-.2751072961373391};
 assert.deepEqual(etfFilterReasons(etf,ETF_PRESETS.default.values),['年化波動 66.19% > 上限 35%','60日回撤幅度 27.51% > 上限 20%']);
 assert.deepEqual(etfFilterReasons(etf,ETF_PRESETS.loose.values),['年化波動 66.19% > 上限 60%']);
 assert.equal(matchesEtfFilters(etf,{...ETF_PRESETS.default.values,minTurnover:'',maxVolatility:'',maxDrawdown:'',special:'all'}),true);
});
test('unrestricted preset includes flagged and missing-metric ETFs and restores by value',()=>{
 const values=ETF_PRESETS.all.values;
 assert.equal(matchesEtfFilters({special:true,trend:'歷史不足',breakout20:null,turnover20:null,volatility20:null,drawdown60:null},values),true);
 assert.deepEqual(restoreEtfFilters(JSON.stringify({version:1,values})),{profile:'all',values});
 assert.equal(matchesEtfFilters(item,{...values,minTurnover:'21'}),false);
 assert.equal(matchesEtfFilters(item,{...values,minTurnover:'20'}),true);
});

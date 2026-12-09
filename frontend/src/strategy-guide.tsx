type Any=Record<string,any>;
export default function StrategyGuide({mode,values}:{mode:string,values?:Any}){
 const p=values||{};const original=mode!=='price_first';
 const cards=original?[
 ['A 營運轉機','先看近三月營收與單季營益轉盈／年增，再看60日整理、20日收斂及當日突破。','此模式以基本面作為入選條件，並非純短線雷達。'],
 ['B 強勢整理','前段漲幅：第80個交易日前 → 第20個交易日前，共60個交易日的價格變化；最近20日是整理區。','還需60日均線趨勢、營運及當日突破；過去漲幅本身不代表今天發動。'],
 ['C 跌後復原','以此前60日最低收盤／此前120日最高收盤－1估計跌幅，再看營收、營益率改善及突破。','這是較長回看代理值；完整發動還需正營益率與四季正營業現金流。']
 ]:[
 ['A 盤整放量突破',`回看前 ${p.base_days??20} 個交易日整理；今日首次收盤突破這段最高價。`,`整理區間上限 ${p.base_range??25}%；仍須共同的近期動能、量比與K棒品質通過。`],
 ['B 短線強勢整理再起',`前段 = 最近整理之前的 ${p.impulse_days??10} 個交易日；最近 ${p.pause_days??5} 日是整理期。`,`前段至少漲 ${p.impulse_gain??12}%，最近整理區間 ≤ ${p.pause_range??12}%；今日首次突破整理高點。`],
 ['C 跌後短線復原',`前段 = 最近 ${p.pause_days??5} 日整理之前的 ${p.recovery_days??20} 個交易日；今日突破前 ${p.recovery_breakout??10} 日高點。`,`前段至少跌 ${p.prior_drop??12}%；近期低點不再下降且站上10日均線。`]
 ];
 return <div className="strategy-guide"><p><strong>{original?'原規格 A_B_C_v0.1':'短線價量 PV_SHORT_v1'}</strong> · {original?'營運與型態共同篩選。':'先找近期價量訊號，再核對基本面、產業與公告。財報缺少或未達營運成長，不直接否決價量第一層。'}</p><div className="strategy-explanations">{cards.map(([title,body,note])=><article key={title}><h3>{title}</h3><p>{body}</p><p className="minor">{note}</p></article>)}</div>{!original&&<><p>共同發動條件：今日漲幅 ≥ {p.day_gain??3}%，最近 {p.recent_days??5} 交易日累積漲幅 ≥ {p.recent_gain??8}%，當日量 ÷ 前20日均量 ≥ {p.rvol??2} 倍；收盤位於當日振幅的上方 {100-(p.close_location??70)}% 區域，上影線占振幅 ≤ {p.upper_wick??25}%，且突破延伸未超出上限。</p><p className="minor">「交易日」排除休市日：5／10／20日大約是一／二／四週，非固定曆日。B 預設前段比較 t−15 到 t−5 的收盤價，整理取 t−5 至 t−1；t 是掃描日。這是可調的研究預設，沒有通用的「妖股標準」。背景觀察也要求近期上漲及量能，半年前上漲不構成目前訊號。長上影線、過度延伸及近期不動，都可能讓股票不通過。</p></>}<p className="minor">盤後日線無法辨識大戶身分、委託買單或確認吸籌。放量突破是價量事實，不等於已證實主力進場；基本面與交易狀態缺口仍保留供第二層核對。</p></div>
}

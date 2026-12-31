// Deterministic, bounded, exact-template reviewers only. Unsupported questions
// are exceptions, not failures or invented academic approvals. No AI calls.
const norm=x=>typeof x==='string'?x.trim().replace(/\s+/g,' '):'';
const sig=(givens,unknown,reasoning_steps)=>({givens,unknown,reasoning_steps});
const result=(row,rule,answer,evidence,signature)=>{
 const opts=['option_a','option_b','option_c','option_d'].map(k=>norm(row[k]));
 const matching=opts.map((x,i)=>answer(x)?i:-1).filter(i=>i>=0);
 const expected=matching.length===1?'ABCD'[matching[0]]:null;
 const verified=expected!==null&&row.correct_option===expected&&norm(row.answer)===opts[matching[0]];
 return {version:'eib-deterministic-v1',status:verified?'verified_supported':'needs_review',rule,expected_option:expected,evidence,signature};
};
export function verifyDraft(row){
 const q=norm(row?.question_text);
 // Strict template prevents a certificate for one problem being applied to another.
 if(q==='A designer estimates the mechanical power P extracted from flowing air using a model P = k ρ^a v^b A^c, where ρ is the air density, v is the airflow speed, A is the cross-sectional area and k is dimensionless. Which exponents make the model dimensionally consistent?'){
  return result(row,'dimensional_power',x=>/^a\s*=\s*1,\s*b\s*=\s*3,\s*c\s*=\s*1$/.test(x),
   'Mass balance a=1, time balance b=3, length balance -3a+b+2c=2 gives c=1.',
   sig('Mechanical power, air density, airflow speed and cross-sectional area in a dimensionless-coefficient monomial model.','Determine the three dimensional exponents.',['Match mass exponents.','Match time exponents.','Match length exponents.']));
 }
 let m=q.match(/^Two laboratory methods measure the radius and height of a cylinder to calculate its volume\. Method A has maximum relative uncertainties of (\d{1,2})% in radius and (\d{1,2})% in height\. Method B has maximum relative uncertainties of (\d{1,2})% in radius and (\d{1,2})% in height\. Using first-order worst-case propagation, which method has the smaller maximum percentage uncertainty in volume, and by how many percentage points\?$/);
 if(m){
  const [ar,ah,br,bh]=m.slice(1).map(Number),a=2*ar+ah,b=2*br+bh,d=Math.abs(a-b),win=a<b?'A':'B';
  return result(row,'cylinder_uncertainty_comparison',x=>a===b?x==='Both give the same uncertainty':x===win+', by '+d+' percentage point'+(d===1?'':'s'),
   'V=πr²h; worst-case A='+a+'%, B='+b+'%; '+(a===b?'equal.':win+' smaller by '+d+' percentage points.'),
   sig('Two measurements of cylinder radius and height with relative uncertainties.','Compare worst-case propagated volume uncertainties and their difference in percentage points.',['Use V=πr²h.','Compute 2 times the radius uncertainty plus the height uncertainty for each method.','Compare the results and calculate their difference.']));
 }
 m=q.match(/^A (\d{1,3}) kg particle follows the planar trajectory r\(t\)=\((\d{1,3})t\)i\+\(t²−t³\)j metres, with t in seconds\. For t>0, at what instant is the torque about the origin zero while the angular momentum about the origin is nonzero\?$/);
 if(m&&Number(m[1])>0&&Number(m[2])>0){
  return result(row,'trajectory_torque_zero',x=>/^1\s*\/\s*3\s*s$/.test(x),
   'For x=at and y=t²−t³, torque is ma t(2−6t); t=1/3 s. Lz=ma(t²−2t³)=ma/27, nonzero.',
   sig('A particle mass and planar trajectory r(t) with x linear and y cubic in time.','Find positive time when torque about the origin is zero while angular momentum is nonzero.',['Differentiate position to obtain velocity and acceleration.','Compute torque r×ma and solve its positive zero.','Evaluate angular momentum r×mv at that time.']));
 }
 return {version:'eib-deterministic-v1',status:'needs_review',rule:'unsupported',expected_option:null,evidence:'No validated deterministic rule applies to this exact question template.',signature:null};
}

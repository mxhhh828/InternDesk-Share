// 在源代码目录运行 node test_webcopy.mjs。仅用合成草稿，离线测试网申助手。
import {strict as assert} from 'node:assert'
import {readFileSync} from 'node:fs'
const src=readFileSync(new URL('./studio/applycopy.js',import.meta.url))
const {variants,motivation,brief,destinations}=await import('data:text/javascript;base64,'+src.toString('base64'))
const parts=[
  '老师您好！',
  '我想申请示例证券的研究实习岗位。我是示例学校的示例同学，2030年毕业。',
  '我很想弄清楚，股价和商品价格在不同时间段的关系会不会变化。我想先检查样本范围和数据更新频率，特别关心数据发布时间与模型用到的日期是否一致。',
  '如果有机会加入，我愿意先复现已有的数据分析，再把样本范围和每次回归使用的变量逐项记录下来。',
  '我可以在一月中下旬到岗，连续实习3~6个月。简历附在邮件里，谢谢您！',
  '未署真名\n13800000000\nstudent@example.org'
]
const draft=parts.join('\n\n')
const forms=variants(draft)
assert.deepEqual(forms.map(x=>x[0]),['core','brief','full'])
assert.equal(forms[0][2],parts.slice(2,4).join('\n\n'))
assert.equal(forms[2][2],draft)
const short=forms[1][2]
assert(short.length>24 && short.length<=100)
assert(/[。！？]$/.test(short))
for (const sentence of short.split(/(?<=[。？！])/)) assert(draft.includes(sentence))
assert(!short.includes('2030')&&!short.includes('@'))
assert.equal(motivation(draft.replaceAll('\n','\r\n')),forms[0][2])
assert.equal(motivation('姓名：示例同学\n投递方式：邮件\n电话：待填\n谢谢您阅读。'),'')
assert.equal(motivation('Why I am interested in this role: Working on energy markets.\nRelevant experience: Previous work on energy data.\nPast work example: see CV.'),'Working on energy markets.\n\nPrevious work on energy data.')
assert.equal(brief('短文无需压缩。'),'')
assert.equal(brief('不能截断'.repeat(55)+'。'),'')
assert.deepEqual(variants(''),[['full','邮件全文','']])
const fields=['我是示例大学的小明，目前读大二，2030年毕业。','我叫小明，是示例大学统计学专业的学生。写信是想申请行业研究实习。','我可以在一月中下旬到岗，连续实习3~6个月。','随信附上简历，谢谢您抽空阅读！','邮箱 student@example.org。']
for(const intro of fields)assert.equal(motivation(intro+'\n\n'+parts[2]),parts[2])
const job='https://example.org/single/job'
const mention='https://qzzyd.com/j/33'
const source='https://example.edu.cn/jobs/3'
const fake='https://candidate.invalid/position/job'
const rows=destinations({source,links:[{url:fake},{url:mention},{url:source},{url:job,direct:true},{url:job,direct:true},{url:'file:///a.pdf'},{url:'http://unsafe.invalid'},{url:'https://name:secret@example.org/'},{url:'https://example.org:8181/'},{url:'url'}]})
assert.deepEqual(rows.map(r=>r.kind),['岗位申请','招聘原文','岗位说明','文内链接'])
assert.deepEqual(rows.map(r=>r.url),[job,source,mention,fake])
console.log('PASS application copy, privacy, short form and link ordering')

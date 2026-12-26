<script setup lang="ts">
import { computed, ref } from 'vue'
import review from '@/data/review.json'

const index = ref(0)
const round = ref(1)
const active = computed(() => review.questions[index.value])
const trials = computed(() => active.value?.trials.filter(t => t.round === round.value))
const r = review.retrieval
const label = (id: string) => id === 'deepseek-flash' ? 'DeepSeek Flash' : 'DeepSeek V4 Pro'
</script>

<template>
  <details class="card review">
    <summary>AI 实测记录 · 对照 12 道题的三轮引文</summary>
    <p>2026 年 12 月 26 日保存的联测结果。查看记录不会调用模型。</p>
    <h3>同一套房，何时需要追问？</h3>
    <p>询问「这套房该先核对哪一项？」时，顾问先检索资料，再决定是否查成交。两次都使用朝阳区 90 ㎡ 两居室。</p>
    <div class="pair">
      <section v-for="(notes, key) in review.cases" :key="key">
        <strong>{{ key === 'district' ? '仅填朝阳区' : '再填望京商圈' }}</strong>
        <ol><li v-for="note in notes" :key="note">{{ note }}</li></ol>
      </section>
    </div>
    <h3>搜到相似段落，足够回答吗？</h3>
    <p>全库检索的 {{ r.n }} 道事实题中，{{ r.top1 }} 道首条命中指定原文，{{ r.top4 }} 道在前四条内命中。安全检查拦下的 {{ review.blocked.length }} 道计作未命中。另有 {{ review.negative }} 道缺少依据的问题，仍有 {{ review.negative - review.empty }} 道搜到了相似片段。</p>
    <p>联测预选 8 道事实题和 4 道主题相近但无依据的问题。下方分别统计引文是否包含指定原文短语、模型是否拒答，以及三轮引文列表是否完全相同。</p>
    <div class="pair">
      <section v-for="m in review.models" :key="m.name">
        <strong>{{ label(m.name) }}</strong>
        <div>引文命中 {{ m.linked }}/{{ m.supported }} · 拒答 {{ m.abstained }}/{{ m.unsupported }}</div>
        <div>三轮完全相同 {{ m.stable }}/{{ review.questions.length }} 题</div>
        <div>请求耗时中位数 {{ m.ms }} ms</div>
      </section>
    </div>
    <div class="controls">
      <label>选择问题
        <select v-model="index" class="select">
          <option v-for="(q, i) in review.questions" :key="q.id" :value="i">{{ q.id }} · {{ q.question }}</option>
        </select>
      </label>
      <label>查看轮次
        <select v-model="round" class="select"><option v-for="n in 3" :key="n" :value="n">第 {{ n }} 轮</option></select>
      </label>
    </div>
    <div v-if="active" aria-live="polite">
      <strong>{{ active.question }}</strong>
      <p v-if="active.fact">目标小节「{{ active.section }}」 · 指定短语「{{ active.fact }}」</p>
      <p v-else>预期拒答，现有资料不能证实这个问题。</p>
      <div class="pair">
        <section v-for="t in trials" :key="t.name">
          <strong>{{ label(t.name) }}</strong>
          <p v-if="t.status === 'abstained'">未选取引文，依据不足。</p>
          <p v-for="q in t.quotes" :key="q.source + q.quote">{{ q.quote }} <small>〔{{ q.source }}〕</small></p>
        </section>
      </div>
    </div>
    <p>事实题由 Flash 根据知识库生成，缺少依据的题由开发侧编写。两款模型来自同一厂商。重复作答不增加独立题数，短语命中也无法证明整段语义准确。尚待独立人工盲测。</p>
  </details>
</template>

<style scoped>
.review { padding: 15px 18px; line-height: 1.7; font-size: 15px; min-width: 0; overflow-wrap: anywhere; color: var(--ink); }
summary { cursor: pointer; font-weight: 600; }
p, ol { margin: 8px 0; color: var(--ink-soft); }
h3 { font-size: 17px; margin-top: 20px; }
.pair, .controls { display: grid; grid-template-columns: repeat(2,minmax(0,1fr)); gap: 12px; margin: 10px 0; }
section { padding: 13px 16px; background: rgba(31,114,125,.06); border-radius: 10px; }
ol { padding-left: 1.4em; }
.controls { grid-template-columns: minmax(0,1fr) 130px; }
label, select { min-width: 0; max-width: 100%; }
select { width: 100%; display: block; margin-top: 5px; text-overflow: ellipsis; }
@media(max-width:720px) { .pair, .controls { grid-template-columns: minmax(0,1fr); } }
</style>

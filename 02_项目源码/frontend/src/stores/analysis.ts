import { defineStore } from 'pinia'
import { ref } from 'vue'
import type { ValuationResult, VisionResult } from '@/types'
import type { BeijingInputs, BeijingResult } from '@/api/beijing'

export const useAnalysisStore = defineStore('analysis', () => {
  const valuation = ref<ValuationResult | null>(null)
  const vision = ref<VisionResult | null>(null)
  const beijing = ref<BeijingInputs | null>(null)
  const compareArea = ref<number | null>(null)
  const beijingResult = ref<BeijingResult | null>(null)
  const beijingBaseline = ref<BeijingResult | null>(null)
  const linkImageToAgent = ref(false)

  function setValuation(value: ValuationResult) {
    valuation.value = value
  }
  function setVision(value: VisionResult | null) {
    vision.value = value
  }
  return { valuation, vision, beijing, compareArea, beijingResult, beijingBaseline, linkImageToAgent, setValuation, setVision }
})

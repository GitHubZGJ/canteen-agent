<script lang="ts">
import { BarChart, LineChart } from 'echarts/charts'
import { GridComponent, LegendComponent, TooltipComponent } from 'echarts/components'
import { init, use, type EChartsType } from 'echarts/core'
import { CanvasRenderer } from 'echarts/renderers'

use([CanvasRenderer, BarChart, LineChart, GridComponent, LegendComponent, TooltipComponent])
</script>

<script setup lang="ts">
import type { EChartsOption } from 'echarts'
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
const props = defineProps<{ option: EChartsOption; height?: string; instant?: boolean }>()
const el = ref<HTMLDivElement>()
let chart: EChartsType | null = null

let observer: ResizeObserver
function render(option: EChartsOption) {
  if (!chart || !el.value) return
  el.value.dataset.chartReady = 'false'
  chart.setOption({
    color: ['#116f67', '#c57221', '#4d73ac', '#9d5263', '#648a42', '#6b649f'],
    textStyle: { fontFamily: 'system-ui, Microsoft YaHei, sans-serif', color: '#465e65' },
    animation: !props.instant && !window.matchMedia('(prefers-reduced-motion: reduce)').matches,
    animationDuration: 320,
    animationDurationUpdate: 180,
    ...option,
  }, true)
}

onMounted(() => {
  chart = init(el.value!)
  chart.on('finished', () => {
    if (el.value) el.value.dataset.chartReady = 'true'
  })
  render(props.option)
  observer = new ResizeObserver(() => {
    const node = el.value
    if (chart && node?.clientWidth && node.clientHeight &&
        (node.clientWidth !== chart.getWidth() || node.clientHeight !== chart.getHeight())) chart.resize()
  })
  observer.observe(el.value!)
})

watch(() => props.option, render)

onBeforeUnmount(() => {
  observer?.disconnect()
  chart?.dispose()
})
</script>

<template>
  <div ref="el" :style="{ height: height || '320px', width: '100%' }" />
</template>

<script setup lang="ts">
import { ElOption } from 'element-plus'
import type { DishOption } from '../api/types'

defineProps<{ dishes: DishOption[] }>()
</script>

<template>
  <el-option v-for="dish in dishes" :key="dish.id"
    :label="`${dish.name}（${dish.stall_name}）`" :value="dish.id" />
</template>

<script setup lang="ts" generic="T extends string | number">
import { ElOption, ElSelect } from "element-plus";

export interface SelectOption<V extends string | number = string | number> {
  label: string;
  value: V;
  disabled?: boolean;
}

const props = withDefaults(
  defineProps<{
    modelValue: T | undefined;
    options: readonly SelectOption<T>[];
    placeholder?: string;
    disabled?: boolean;
    ariaLabel?: string;
    teleported?: boolean;
  }>(),
  {
    placeholder: "请选择",
    disabled: false,
    ariaLabel: undefined,
    teleported: true,
  },
);

const emit = defineEmits<{
  "update:modelValue": [value: T];
  change: [value: T];
}>();

function handleUpdate(value: T) {
  emit("update:modelValue", value);
}

function handleChange(value: T) {
  emit("change", value);
}
</script>

<template>
  <ElSelect
    class="ep-select"
    popper-class="ep-select-popper"
    :model-value="props.modelValue"
    :placeholder="props.placeholder"
    :disabled="props.disabled"
    :aria-label="props.ariaLabel"
    :teleported="props.teleported"
    @update:model-value="handleUpdate"
    @change="handleChange"
  >
    <ElOption
      v-for="item in props.options"
      :key="String(item.value)"
      :label="item.label"
      :value="item.value"
      :disabled="item.disabled"
    />
  </ElSelect>
</template>

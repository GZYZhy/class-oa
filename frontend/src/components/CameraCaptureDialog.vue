<!--
  电脑端摄像头取图

  手机上不需要这个：直接给 input 加 capture 属性就会调起系统相机。桌面浏览器没有
  capture，只能 getUserMedia（这个能力在非 HTTPS 或 localhost 之外拿不到，所以
  打开失败要给出可读的原因，而不是一直转圈）。

  用法：v-model 控开关，收到 captured 事件拿到 File 直接当用户选的图用
-->
<template>
  <el-dialog
    v-model="visible"
    title="拍照"
    width="min(92vw, 560px)"
    :close-on-click-modal="false"
    append-to-body
    @closed="stop"
  >
    <div class="cam-stage">
      <video ref="videoEl" class="cam-video" playsinline muted></video>
      <div v-if="loading" class="cam-mask">正在打开摄像头…</div>
      <div v-else-if="error" class="cam-mask cam-mask-error">{{ error }}</div>
    </div>
    <div v-if="tip" class="cam-tip">{{ tip }}</div>
    <template #footer>
      <el-button @click="visible = false">取消</el-button>
      <el-button type="primary" :disabled="loading || !!error" @click="shoot">拍下</el-button>
    </template>
  </el-dialog>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { ElMessage } from 'element-plus'

const props = defineProps({
  modelValue: { type: Boolean, default: false },
  // 不同场景要拍的东西不一样（证明材料的纸 vs 签到现场），底部提示跟着换
  tip: {
    type: String,
    default: '把要拍的内容摆正、占满画面，光线不均没关系，提交前会自动处理'
  }
})
const emit = defineEmits(['update:modelValue', 'captured'])

const visible = computed({
  get: () => props.modelValue,
  set: (value) => emit('update:modelValue', value)
})

const videoEl = ref(null)
const loading = ref(false)
const error = ref('')
let stream = null

watch(visible, async (open) => {
  if (open) await start()
  else stop()
})

async function start() {
  stop()
  error.value = ''
  loading.value = true
  // 等弹窗把 video 渲染出来再要流，否则拿到流时 ref 还是 null
  await nextTick()
  try {
    if (!navigator.mediaDevices?.getUserMedia) {
      throw new Error('unsupported')
    }
    const next = await navigator.mediaDevices.getUserMedia({
      video: { facingMode: { ideal: 'environment' } },
      audio: false
    })
    // 等权限期间用户可能已经把弹窗关了，这时立刻停掉，别让摄像头一直亮着
    if (!visible.value) {
      next.getTracks().forEach((track) => track.stop())
      return
    }
    stream = next
    if (videoEl.value) {
      videoEl.value.srcObject = next
      await videoEl.value.play()
    }
  } catch (e) {
    error.value =
      e?.name === 'NotAllowedError'
        ? '摄像头权限被拒绝，请在地址栏允许摄像头后重试'
        : e?.name === 'NotFoundError'
          ? '没有找到可用的摄像头'
          : '无法打开摄像头，请检查是否被其他程序占用'
  } finally {
    loading.value = false
  }
}

function stop() {
  if (stream) {
    stream.getTracks().forEach((track) => track.stop())
    stream = null
  }
  if (videoEl.value) videoEl.value.srcObject = null
}

// 父组件直接卸载（换卷、路由跳走）时 dialog 的 closed 不会触发，这里兜一道，
// 否则摄像头指示灯会一直亮着
onBeforeUnmount(stop)

async function shoot() {
  const video = videoEl.value
  if (!video || !video.videoWidth) {
    ElMessage.warning('摄像头还没准备好')
    return
  }
  const canvas = document.createElement('canvas')
  canvas.width = video.videoWidth
  canvas.height = video.videoHeight
  canvas.getContext('2d').drawImage(video, 0, 0, canvas.width, canvas.height)
  const blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.92))
  if (!blob) {
    ElMessage.error('拍照失败，请重试')
    return
  }
  visible.value = false
  emit('captured', new File([blob], `camera-${Date.now()}.jpg`, { type: 'image/jpeg' }))
}
</script>

<style scoped>
.cam-stage {
  position: relative;
  aspect-ratio: 4 / 3;
  background: #0b0b0d;
  border-radius: 10px;
  overflow: hidden;
}
.cam-video {
  width: 100%;
  height: 100%;
  object-fit: cover;
  display: block;
}
.cam-mask {
  position: absolute;
  inset: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  color: #fff;
  font-size: 14px;
  background: rgba(0, 0, 0, 0.55);
  padding: 0 24px;
  text-align: center;
}
.cam-mask-error {
  color: #ffd7d7;
}
.cam-tip {
  margin-top: 10px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
  line-height: 1.6;
}
</style>

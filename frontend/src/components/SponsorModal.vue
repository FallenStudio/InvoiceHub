<script setup lang="ts">
import { computed, reactive, ref } from "vue";
import WsModal from "./WsModal.vue";

interface CoffeeTier {
  id: "luckin" | "manner" | "peets";
  label: string;
  price: string;
  priceValue: string;
  note: string;
  cupSrc: string;
  cupAlt: string;
  alipayQrSrc: string;
}

const ASSET_VERSION = "20261226-ws18-1";
const WECHAT_QR_SRC = `/static/sponsor/qr-wechat-reward.png?v=${ASSET_VERSION}`;

const COFFEE_TIERS: readonly [CoffeeTier, CoffeeTier, CoffeeTier] = [
  {
    id: "luckin",
    label: "请喝杯瑞幸",
    price: "¥9.9",
    priceValue: "9.90",
    note: "提神续命，今晚再压几个边界用例！",
    cupSrc: `/static/sponsor/coffee-iced-americano.webp?v=${ASSET_VERSION}`,
    cupAlt: "冰美式玻璃杯插画",
    alipayQrSrc: `/static/sponsor/qr-alipay-9_9.png?v=${ASSET_VERSION}`,
  },
  {
    id: "manner",
    label: "请喝杯 Manner",
    price: "¥19.9",
    priceValue: "19.90",
    note: "奶泡满格，继续打磨对账与凭证体验！",
    cupSrc: `/static/sponsor/coffee-latte.webp?v=${ASSET_VERSION}`,
    cupAlt: "暖白陶瓷拉花拿铁插画",
    alipayQrSrc: `/static/sponsor/qr-alipay-19_9.png?v=${ASSET_VERSION}`,
  },
  {
    id: "peets",
    label: "请喝杯皮爷",
    price: "¥39.9",
    priceValue: "39.90",
    note: "满血复活，下一版大功能立刻安排上！",
    cupSrc: `/static/sponsor/coffee-mocha.webp?v=${ASSET_VERSION}`,
    cupAlt: "深焙曜黑陶瓷摩卡插画",
    alipayQrSrc: `/static/sponsor/qr-alipay-39_9.png?v=${ASSET_VERSION}`,
  },
];

const props = withDefaults(
  defineProps<{
    companionDays?: number;
    developerName?: string;
  }>(),
  {
    developerName: "手冻僵的Fallen",
  },
);

const emit = defineEmits<{ close: [] }>();

const selectedTierId = ref<CoffeeTier["id"]>("manner");
const failedUrls = reactive<Record<string, boolean>>({});

const activeTier = computed<CoffeeTier>(
  () => COFFEE_TIERS.find((item) => item.id === selectedTierId.value) ?? COFFEE_TIERS[1],
);

const hasCompanionDays = computed(() =>
  Number.isSafeInteger(props.companionDays) && (props.companionDays ?? 0) > 0,
);
const alipayState = ref<"loading" | "ready" | "failed">("loading");

function selectTier(id: CoffeeTier["id"]): void {
  if (selectedTierId.value === id && alipayState.value !== "failed") return;
  alipayState.value = "loading";
  selectedTierId.value = id;
}

// Each tier gets a new image node. A delayed load/error from an old node cannot affect the new amount.
function settleAlipay(event: Event): void {
  const image = event.currentTarget as HTMLImageElement;
  if (!image.parentElement || image.getAttribute("src") !== activeTier.value.alipayQrSrc) return;
  alipayState.value = event.type === "load" ? "ready" : "failed";
}

function onTierKeydown(event: KeyboardEvent, index: number): void {
  if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
  event.preventDefault();
  const delta = event.key === "ArrowRight" ? 1 : -1;
  const nextIndex = (index + delta + COFFEE_TIERS.length) % COFFEE_TIERS.length;
  const nextTier = COFFEE_TIERS[nextIndex];
  if (nextTier) {
    selectTier(nextTier.id);
    const group = (event.currentTarget as HTMLElement).parentElement;
    group?.querySelectorAll("button")[nextIndex]?.focus();
  }
}

function markAssetFailed(url: string): void {
  failedUrls[url] = true;
}
</script>

<template>
  <WsModal
    title="请作者喝杯咖啡"
    :subtitle="`独立开源维护 · ${developerName}`"
    @close="emit('close')"
  >
    <div class="sponsor-modal">
      <div class="sponsor-hero">
        <span class="brand sponsor-avatar" aria-hidden="true">hi.</span>
        <div class="sponsor-hero__copy">
          <h4>咖啡加持，InvoiceHub 动力全开！</h4>
          <p v-if="hasCompanionDays" class="sponsor-companion">感谢您陪伴本地整理账前资料 {{ companionDays }} 天。</p>
        </div>
      </div>

      <p class="sponsor-intro">
        InvoiceHub 是个独立维护的开源项目，希望把每月理票、算成本与核对的重复活交还给本机。如果哪天你心血来潮想请作者喝杯咖啡，那真的会开心到不行！
      </p>

      <div class="sponsor-tiers" role="group" aria-label="选择请喝的咖啡档位">
        <button
          v-for="(tier, index) in COFFEE_TIERS"
          :key="tier.id"
          type="button"
          class="sponsor-tier"
          :class="{ 'sponsor-tier--active': tier.id === activeTier.id }"
          :aria-pressed="tier.id === activeTier.id"
          @click="selectTier(tier.id)"
          @keydown="onTierKeydown($event, index)"
        >
          <span class="sponsor-tier__art">
            <img
              v-if="!failedUrls[tier.cupSrc]"
              class="sponsor-tier__img"
              :src="tier.cupSrc"
              :alt="tier.cupAlt"
              width="66"
              height="66"
              decoding="async"
              draggable="false"
              @error="markAssetFailed(tier.cupSrc)"
            />
            <span v-else class="sponsor-tier__fallback" aria-hidden="true">{{ tier.price }}</span>
          </span>
          <strong class="sponsor-tier__name">{{ tier.label }}</strong>
          <span class="sponsor-tier__price">{{ tier.price }}</span>
        </button>
      </div>

      <p class="sponsor-cheer" role="status" aria-live="polite">{{ activeTier.note }}</p>

      <div class="sponsor-qr-grid" aria-label="扫码赞赏渠道">
        <section class="sponsor-qr-card" aria-label="微信赞赏码">
          <div class="sponsor-qr-card__head">
            <span class="sponsor-channel-dot sponsor-channel-dot--wechat" aria-hidden="true" />
            <strong>微信赞赏码</strong>
          </div>
          <!-- Always keep a pure-white quiet zone and disable skin/dark-mode inversion so codes stay scannable. -->
          <div class="sponsor-qr-frame">
            <img
              v-if="!failedUrls[WECHAT_QR_SRC]"
              class="sponsor-qr-img"
              :src="WECHAT_QR_SRC"
              alt="微信赞赏码"
              width="156"
              height="156"
              decoding="async"
              draggable="false"
              @error="markAssetFailed(WECHAT_QR_SRC)"
            />
            <div v-else class="sponsor-qr-fallback">微信赞赏码暂时无法显示</div>
          </div>
          <p class="sponsor-qr-caption">微信扫一扫 · 扫码后可点选或自填金额（单笔上限 ¥200）</p>
        </section>

        <section class="sponsor-qr-card" aria-label="支付宝固定金额收钱码">
          <div class="sponsor-qr-card__head">
            <span class="sponsor-channel-dot sponsor-channel-dot--alipay" aria-hidden="true" />
            <strong>支付宝 · 已设 {{ activeTier.price }}</strong>
          </div>
          <div class="sponsor-qr-frame">
            <img
              v-if="alipayState !== 'failed'"
              :class="{ 'sponsor-qr-img--loading': alipayState === 'loading' }"
              :key="activeTier.id"
              class="sponsor-qr-img"
              :src="activeTier.alipayQrSrc"
              :alt="`支付宝收钱码 ${activeTier.price}（${activeTier.label}）`"
              width="156"
              height="156"
              decoding="async"
              draggable="false"
              @load="settleAlipay"
              @error="settleAlipay"
            />
            <div v-else class="sponsor-qr-fallback" role="status">支付宝收钱码暂时无法显示，请稍后重试</div>
          </div>
          <p class="sponsor-qr-caption">支付宝扫一扫 · 已预填 ¥{{ activeTier.priceValue }}（{{ activeTier.label }}）</p>
        </section>
      </div>

      <div class="sponsor-footer">
        <p class="sponsor-disclaimer">
          纯属自愿心意赞赏，用于支持业余开源维护与文档整理；软件全部功能永久免费，打赏不解锁额外功能，不构成商业授权，也不提供开票服务。咖啡品牌名仅作金额趣味比喻，与相关品牌无任何关联。
        </p>
        <button type="button" class="primary sponsor-close-btn" @click="emit('close')">关闭</button>
      </div>
    </div>
  </WsModal>
</template>

<style scoped>
.sponsor-modal {
  display: grid;
  gap: 8px;
}

.sponsor-hero {
  display: flex;
  align-items: center;
  gap: 12px;
}

.sponsor-avatar {
  flex: 0 0 auto;
  width: 44px;
  height: 44px;
  margin: 0;
  border-radius: 50%;
  font-size: 18px;
}

.sponsor-hero__copy {
  min-width: 0;
  display: grid;
  gap: 3px;
}

.sponsor-hero__copy h4 {
  margin: 0;
  font-size: 16px;
  line-height: 1.3;
}

.sponsor-companion {
  margin: 1px 0 0;
  justify-self: start;
  display: inline-flex;
  align-items: center;
  padding: 2px 10px;
  border: 1px solid var(--ws-active-line, var(--line));
  border-radius: 999px;
  background: var(--ws-selected, var(--surface-2));
  font-size: 12px;
  font-weight: 600;
  color: var(--text);
}

.sponsor-intro {
  margin: 0;
  font-size: 13px;
  line-height: 1.55;
  color: var(--muted);
}

.sponsor-tiers {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
  padding: 8px 10px;
  border: 1px solid var(--line);
  border-radius: 10px;
  background: var(--surface-2);
}

.sponsor-tier {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: flex-start;
  gap: 3px;
  min-height: 0;
  padding: 7px 6px 8px;
  border: 1.5px solid transparent;
  border-radius: 10px;
  background: transparent;
  color: var(--text);
  box-shadow: none;
  cursor: pointer;
  transition: transform 0.16s ease, border-color 0.16s ease, background-color 0.16s ease;
}

.sponsor-tier:hover {
  background: var(--surface);
  border-color: var(--line-strong, var(--line));
}

.sponsor-tier--active {
  background: var(--ws-selected, var(--surface));
  border-color: var(--ws-active-line, var(--accent));
  box-shadow: 0 6px 16px color-mix(in srgb, var(--accent) 18%, transparent);
  transform: translateY(-2px);
}

.sponsor-tier__art {
  width: 66px;
  height: 66px;
  display: grid;
  place-items: center;
}

.sponsor-tier__img {
  width: 66px;
  height: 66px;
  display: block;
  object-fit: contain;
  filter: drop-shadow(0 5px 10px rgba(0, 0, 0, 0.14));
}

.sponsor-tier__fallback {
  font-size: 15px;
  font-weight: 700;
  color: var(--muted);
}

.sponsor-tier__name {
  font-size: 13px;
  line-height: 1.3;
  text-align: center;
}

.sponsor-tier__price {
  padding: 1px 8px;
  border-radius: 999px;
  font-size: 12px;
  font-variant-numeric: tabular-nums;
  color: var(--muted);
}

.sponsor-tier--active .sponsor-tier__price {
  background: var(--accent);
  color: var(--ws-accent-ink, #1d1d1b);
  font-weight: 700;
}

.sponsor-cheer {
  margin: 0;
  padding: 6px 10px;
  border-radius: 8px;
  background: var(--surface-2);
  font-size: 12.5px;
  line-height: 1.45;
  text-align: center;
  color: var(--text);
}

.sponsor-qr-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}

.sponsor-qr-card {
  display: flex;
  flex-direction: column;
  align-items: center;
  gap: 6px;
  min-width: 0;
  padding: 10px;
  border: 1px solid var(--line);
  border-radius: 10px;
  background: var(--surface-2);
}

.sponsor-qr-card__head {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
}

.sponsor-channel-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  flex: 0 0 auto;
}

.sponsor-channel-dot--wechat {
  background: #07c160;
}

.sponsor-channel-dot--alipay {
  background: #1677ff;
}

.sponsor-qr-frame {
  padding: 6px;
  border: 1px solid #e5e7eb;
  border-radius: 10px;
  background: #ffffff;
  color-scheme: light;
}

.sponsor-qr-img {
  width: 156px;
  height: 156px;
  display: block;
  object-fit: contain;
  filter: none;
  mix-blend-mode: normal;
}

.sponsor-qr-img--loading { visibility: hidden; }

.sponsor-qr-fallback {
  width: 156px;
  height: 156px;
  display: grid;
  place-items: center;
  padding: 12px;
  text-align: center;
  font-size: 12.5px;
  color: #525866;
  background: #f8f9fa;
  border-radius: 6px;
}

.sponsor-qr-caption {
  margin: 0;
  font-size: 11.5px;
  line-height: 1.35;
  text-align: center;
  color: var(--muted);
}

.sponsor-footer {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: 12px;
}

.sponsor-disclaimer {
  margin: 0;
  flex: 1;
  min-width: 0;
  font-size: 11px;
  line-height: 1.45;
  color: var(--muted);
}

.sponsor-close-btn {
  flex: 0 0 auto;
}

@media (max-width: 520px) {
  .sponsor-modal { gap: 6px; }
  .sponsor-intro { font-size: 12px; line-height: 1.4; }
  .sponsor-footer {
    flex-direction: column;
    align-items: stretch;
  }
  .sponsor-tiers {
    gap: 6px;
    padding: 8px;
  }

  .sponsor-tier {
    padding: 8px 4px 10px;
  }

  .sponsor-tier__art,
  .sponsor-tier__img {
    width: 52px;
    height: 52px;
  }

  .sponsor-tier__name {
    font-size: 12px;
  }

  .sponsor-tier__price {
    font-size: 12px;
  }

  .sponsor-qr-grid { gap: 6px; }
  .sponsor-qr-card { padding: 6px 3px; }
  .sponsor-qr-frame { padding: 4px; }
  .sponsor-qr-img, .sponsor-qr-fallback {
    width: min(37vw, 156px);
    height: min(37vw, 156px);
  }
  .sponsor-qr-card__head { font-size: 12px; gap: 3px; }
  .sponsor-tier__name { white-space: normal; }
}

@media (max-width: 359px) {
  .sponsor-qr-grid { grid-template-columns: 1fr; }
  .sponsor-qr-img, .sponsor-qr-fallback { width: 156px; height: 156px; }
}

@media (prefers-reduced-motion: reduce) {
  .sponsor-tier {
    transition: none;
  }
  .sponsor-tier--active {
    transform: none;
  }
}
</style>

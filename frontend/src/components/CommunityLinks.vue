<template>
  <section class="community-panel" :class="{ compact }" aria-label="Amber 社区">
    <div class="community-intro">
      <div class="community-eyebrow">Amber 社区</div>
      <h3>和我们保持联系</h3>
      <p>QQ 群、Telegram 与 YouTube</p>
    </div>

    <div class="community-actions">
      <button
        type="button"
        class="community-action"
        title="复制 QQ 群号"
        :aria-label="`复制 QQ 群号 ${QQ_GROUP_NUMBER}`"
        @click="copyQqGroup"
      >
        <i class="fab fa-qq community-icon icon-qq"></i>
        <span class="community-text">
          <strong>QQ 交流群</strong>
          <small>{{ QQ_GROUP_NUMBER }}</small>
        </span>
        <i class="fas fa-copy community-end-icon"></i>
      </button>

      <a
        class="community-action"
        :href="TELEGRAM_CHANNEL_URL"
        target="_blank"
        rel="noopener noreferrer"
        title="打开 Telegram 频道"
      >
        <i class="fab fa-telegram community-icon icon-telegram"></i>
        <span class="community-text">
          <strong>Telegram 频道</strong>
          <small>订阅频道动态</small>
        </span>
        <i class="fas fa-arrow-up-right-from-square community-end-icon"></i>
      </a>

      <div class="community-action community-static">
        <i class="fab fa-youtube community-icon icon-youtube"></i>
        <span class="community-text">
          <strong>{{ YOUTUBE_CHANNEL_LABEL }}</strong>
          <small>我们的社区大本营</small>
        </span>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { ElMessage } from 'element-plus'
import {
  QQ_GROUP_NUMBER,
  TELEGRAM_CHANNEL_URL,
  YOUTUBE_CHANNEL_LABEL,
  copyTextToClipboard,
} from '../utils/community'

withDefaults(defineProps<{ compact?: boolean }>(), {
  compact: false,
})

async function copyQqGroup() {
  const copied = await copyTextToClipboard(QQ_GROUP_NUMBER)
  if (copied) ElMessage.success(`QQ 群号 ${QQ_GROUP_NUMBER} 已复制`)
  else ElMessage.error(`无法自动复制，群号：${QQ_GROUP_NUMBER}`)
}
</script>

<style scoped>
.community-panel {
  display: grid;
  grid-template-columns: minmax(150px, 0.55fr) minmax(0, 1.45fr);
  align-items: center;
  gap: 1.25rem;
  padding: 1.25rem 0;
  border-top: 1px solid var(--border);
  border-bottom: 1px solid var(--border);
}

.community-eyebrow {
  margin-bottom: 0.25rem;
  color: var(--primary);
  font-size: 0.75rem;
  font-weight: 600;
}

.community-intro h3 {
  margin: 0;
  color: var(--text-main);
  font-size: 1rem;
  font-weight: 600;
}

.community-intro p {
  margin: 0.3rem 0 0;
  color: var(--text-secondary);
  font-size: 0.78rem;
}

.community-actions {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  min-width: 0;
}

.community-action {
  display: grid;
  grid-template-columns: 24px minmax(0, 1fr) 14px;
  align-items: center;
  gap: 0.65rem;
  width: 100%;
  min-width: 0;
  min-height: 58px;
  padding: 0.55rem 0.75rem;
  border: 0;
  border-left: 1px solid var(--border);
  background: transparent;
  color: var(--text-main);
  font: inherit;
  text-align: left;
  text-decoration: none;
}

.community-action:first-child {
  border-left: 0;
}

button.community-action,
a.community-action {
  cursor: pointer;
  transition: background-color 0.2s, color 0.2s;
}

button.community-action:hover,
a.community-action:hover {
  background: var(--bg-hover);
  color: var(--primary);
}

.community-icon {
  width: 24px;
  font-size: 1.25rem;
  text-align: center;
}

.icon-qq { color: #12a9e8; }
.icon-telegram { color: #229ed9; }
.icon-youtube { color: #e62117; }

.community-text {
  min-width: 0;
}

.community-text strong,
.community-text small {
  display: block;
  overflow-wrap: anywhere;
}

.community-text strong {
  font-size: 0.82rem;
  font-weight: 600;
}

.community-text small {
  margin-top: 0.2rem;
  color: var(--text-secondary);
  font-size: 0.72rem;
}

.community-end-icon {
  color: var(--text-light);
  font-size: 0.68rem;
}

.community-panel.compact {
  display: block;
  padding: 0.7rem 0 0;
  border-bottom: 0;
}

.compact .community-intro {
  display: none;
}

.compact .community-actions {
  grid-template-columns: repeat(3, minmax(0, 1fr));
}

.compact .community-action {
  grid-template-columns: 20px minmax(0, 1fr);
  gap: 0.4rem;
  min-height: 44px;
  padding: 0.35rem 0.45rem;
  border-left: 1px solid var(--border);
}

.compact .community-action:first-child {
  border-left: 0;
}

.compact .community-icon {
  width: 20px;
  font-size: 1rem;
}

.compact .community-text strong {
  font-size: 0.72rem;
}

.compact .community-text small,
.compact .community-end-icon {
  display: none;
}

.compact .community-action:first-child .community-text small {
  display: block;
  font-size: 0.68rem;
}

@media (max-width: 900px) {
  .community-panel:not(.compact) {
    display: block;
  }

  .community-panel:not(.compact) .community-intro {
    margin-bottom: 0.7rem;
  }
}

@media (max-width: 760px) {
  .community-panel {
    display: block;
  }

  .community-intro {
    margin-bottom: 0.7rem;
  }

  .community-actions {
    grid-template-columns: 1fr;
  }

  .community-action {
    min-height: 46px;
    border-top: 1px solid var(--border);
    border-left: 0;
  }

  .compact .community-actions {
    grid-template-columns: 1fr;
  }

  .compact .community-action {
    grid-template-columns: 24px minmax(0, 1fr) 14px;
    padding: 0.4rem 0.35rem;
    border-left: 0;
  }

  .compact .community-icon {
    width: 24px;
    font-size: 1.15rem;
  }

  .compact .community-text small,
  .compact .community-end-icon {
    display: block;
  }
}
</style>

/**
 * 日期格式转换工具
 * 完全对齐 dayjs/moment.js 格式 <-> espanso strftime 格式
 * 使用 tokenizer 实现，避免单字符误匹配
 */

// dayjs token -> strftime（按长度降序排列，贪心匹配最长）
const dayjsToStrftime: Record<string, string> = {
  'YYYY': '%Y',
  'YY':   '%y',
  'MMMM': '%B',
  'MMM':  '%b',
  'MM':   '%m',
  'M':    '%-m',
  'DD':   '%d',
  'D':    '%-d',
  'dddd': '%A',
  'ddd':  '%a',
  'd':    '%w',
  'HH':   '%H',
  'H':    '%-H',
  'hh':   '%I',
  'h':    '%-I',
  'mm':   '%M',
  'm':    '%-M',
  'ss':   '%S',
  's':    '%-S',
  'A':    '%p',
  'a':    '%P',
  'X':    '%s',
}

// strftime -> dayjs（反向）
const strftimeToDayjs: Record<string, string> = {
  '%Y':  'YYYY',
  '%y':  'YY',
  '%B':  'MMMM',
  '%b':  'MMM',
  '%h':  'MMM',
  '%m':  'MM',
  '%-m': 'M',
  '%d':  'DD',
  '%-d': 'D',
  '%e':  'D',
  '%A':  'dddd',
  '%a':  'ddd',
  '%w':  'd',
  '%u':  'd',
  '%H':  'HH',
  '%-H': 'H',
  '%k':  'H',
  '%I':  'hh',
  '%-I': 'h',
  '%l':  'h',
  '%M':  'mm',
  '%-M': 'm',
  '%S':  'ss',
  '%-S': 's',
  '%p':  'A',
  '%P':  'a',
  '%s':  'X',
  '%%':  '%',
}

const dayjsTokens = Object.keys(dayjsToStrftime).sort((a, b) => b.length - a.length)
const strftimeTokens = Object.keys(strftimeToDayjs).sort((a, b) => b.length - a.length)
const dayjsTokenPattern = new RegExp(dayjsTokens.map(t => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|'))

/**
 * dayjs/moment 格式 -> espanso strftime 格式
 * "YYYY-MM-DD HH:mm:ss A" -> "%Y-%m-%d %H:%M:%S %p"
 */
export function toStrftime(friendly: string): string {
  let result = ''
  for (let index = 0; index < friendly.length;) {
    if (friendly[index] === '[') {
      const end = friendly.indexOf(']', index + 1)
      if (end !== -1) {
        result += friendly.slice(index + 1, end).replace(/%/g, '%%')
        index = end + 1
        continue
      }
    }
    const token = dayjsTokens.find(candidate => friendly.startsWith(candidate, index))
    if (token) {
      result += dayjsToStrftime[token]
      index += token.length
    } else {
      result += friendly[index]
      index += 1
    }
  }
  return result
}

/**
 * espanso strftime 格式 -> dayjs/moment 格式
 * "%Y-%m-%d %H:%M:%S %p" -> "YYYY-MM-DD HH:mm:ss A"
 */
export function fromStrftime(strftime: string): string {
  let result = ''
  let literal = ''

  const flushLiteral = () => {
    if (!literal) return
    const needsEscape = dayjsTokenPattern.test(literal) || literal.includes('%') || literal.includes('[') || literal.includes(']')
    result += needsEscape ? `[${literal}]` : literal
    literal = ''
  }

  for (let index = 0; index < strftime.length;) {
    const token = strftimeTokens.find(candidate => strftime.startsWith(candidate, index))
    if (!token) {
      if (strftime[index] === '%' && index + 1 < strftime.length) {
        flushLiteral()
        result += strftime.slice(index, index + 2)
        index += 2
        continue
      }
      literal += strftime[index]
      index += 1
      continue
    }
    if (token === '%%') {
      literal += '%'
    } else {
      flushLiteral()
      result += strftimeToDayjs[token]
    }
    index += token.length
  }
  flushLiteral()
  return result
}

/**
 * 常用日期格式预设
 */
export const dateFormatPresets = [
  { label: '2025-03-30',          value: 'YYYY-MM-DD' },
  { label: '2025/03/30',          value: 'YYYY/MM/DD' },
  { label: '03/30/2025',          value: 'MM/DD/YYYY' },
  { label: '30-Mar-2025',         value: 'DD-MMM-YYYY' },
  { label: 'March 30, 2025',      value: 'MMMM DD, YYYY' },
  { label: '14:30',               value: 'HH:mm' },
  { label: '14:30:00',            value: 'HH:mm:ss' },
  { label: '02:30 PM',            value: 'hh:mm A' },
  { label: '2025-03-30 14:30',    value: 'YYYY-MM-DD HH:mm' },
  { label: '2025-03-30 14:30:00', value: 'YYYY-MM-DD HH:mm:ss' },
  { label: 'Monday',              value: 'dddd' },
  { label: 'Mon',                 value: 'ddd' },
  { label: '3/30 (无前导零)',      value: 'M/D' },
]

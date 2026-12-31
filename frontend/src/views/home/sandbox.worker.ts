import { simulate } from './simulate'

self.onmessage = ({data}) => {
  try { self.postMessage(simulate(data.form, data.sample, data.values)) }
  catch (error) { self.postMessage({error: error instanceof Error ? error.message : '无法试运行'}) }
}

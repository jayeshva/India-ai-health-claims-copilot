import { useApi } from '../../lib/api'

/* ================================ usage ================================ */
export function Usage() {
  const { data: usage } = useApi<any[]>('/api/ai/usage')
  const total = (usage || []).reduce((a, u) => a + u.cost_inr, 0)
  return (
    <div>
      <div className="flex items-baseline justify-between border-b hair pb-1.5 mb-1">
        <h3 className="text-[14px] font-semibold">Model calls</h3>
        <span className="text-[12px] text-ink-3">total spend <span className="money text-ink">₹{total.toFixed(2)}</span></span>
      </div>
      <table className="tbl">
        <thead><tr><th>Provider</th><th>Model</th><th>Task</th><th>Status</th><th className="r">Calls</th><th className="r">Tokens in / out</th><th className="r">Avg latency</th><th className="r">Cost</th></tr></thead>
        <tbody>
          {usage?.map((u, i) => (
            <tr key={i}>
              <td className="font-mono text-[12px]">{u.provider}</td><td className="text-ink-2">{u.model}</td><td>{u.task}</td>
              <td className={u.status === 'ok' ? 'text-ledger' : u.status === 'cache' ? 'text-ink-3' : 'text-signal'}>{u.status}</td>
              <td className="r num">{u.calls}</td><td className="r num text-ink-2">{u.input_tokens.toLocaleString('en-IN')} / {u.output_tokens.toLocaleString('en-IN')}</td>
              <td className="r num">{(u.avg_latency_ms / 1000).toFixed(1)}s</td><td className="r money">₹{u.cost_inr.toFixed(2)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {!usage?.length && <div className="text-ink-3 text-[12.5px] py-4">No model calls yet.</div>}
    </div>
  )
}

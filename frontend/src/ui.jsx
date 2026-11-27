import { useCallback, useEffect, useRef, useState } from 'react'

export function plural(n, one, few, many) {
  const m10 = n % 10, m100 = n % 100
  if (m10 === 1 && m100 !== 11) return `${n} ${one}`
  if (m10 >= 2 && m10 <= 4 && (m100 < 10 || m100 >= 20)) return `${n} ${few}`
  return `${n} ${many}`
}

export const offersWord = (n) => plural(n, 'оффер', 'оффера', 'офферов')

const regionNames = (() => {
  try { return new Intl.DisplayNames(['ru'], { type: 'region' }) } catch { return null }
})()
export const countryName = (code) => {
  try { return regionNames?.of(code) || code } catch { return code }
}

export function Spinner() {
  return <span className="spinner" aria-hidden="true" />
}

/** Promise-based confirm dialog styled like the rest of the app (no native confirm()). */
export function useConfirm() {
  const [state, setState] = useState(null)
  const resolver = useRef(null)

  const ask = useCallback((opts) => new Promise((resolve) => {
    resolver.current = resolve
    setState(opts)
  }), [])

  const close = (v) => { setState(null); resolver.current?.(v) }

  useEffect(() => {
    if (!state) return
    const onKey = (e) => { if (e.key === 'Escape') close(false); if (e.key === 'Enter') close(true) }
    addEventListener('keydown', onKey)
    return () => removeEventListener('keydown', onKey)
  }, [state]) // eslint-disable-line react-hooks/exhaustive-deps

  const node = state && (
    <div className="modal-bg" onMouseDown={() => close(false)}>
      <div className="modal" role="dialog" aria-modal="true" onMouseDown={(e) => e.stopPropagation()}>
        <h3>{state.title}</h3>
        <p className="muted">{state.text}</p>
        <div className="row gap end">
          <button className="btn ghost" onClick={() => close(false)}>{state.cancel || 'Отмена'}</button>
          <button className={`btn ${state.danger ? 'danger-solid' : 'primary'}`} autoFocus onClick={() => close(true)}>{state.ok || 'Продолжить'}</button>
        </div>
      </div>
    </div>
  )
  return [node, ask]
}

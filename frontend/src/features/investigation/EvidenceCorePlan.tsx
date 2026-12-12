import { Boxes } from 'lucide-react'
import { Pill } from '../../components/ui'

export function EvidenceCorePlan() {
  return <section className="panel planned-panel" aria-labelledby="evidencecore-title">
    <span className="icon-box"><Boxes size={19} aria-hidden="true" /></span>
    <div><h2 id="evidencecore-title">EvidenceCore</h2>
      <p>Proposed decision-certified evidence retrieval. Future results may include signed contributions, omitted bounds, verification, and retrieval measurements.</p></div>
    <Pill>Planned</Pill>
  </section>
}

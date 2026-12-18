import { useEffect, useState } from 'react'
import { Camera, Upload, X } from 'lucide-react'
import type { Db } from '@/data'
import type { Audit, Store, Retailer } from '@/types'
import { Dialog, Button, Textarea, Badge } from '@/components/ui'
import { computeScore } from '@/lib/scoring'
import { updateAudit } from '@/lib/mutations'
import { saveAuditRecord, storeEvidence, loadPhotos, type PhotoFile } from '@/lib/localData'
import { fmtDate } from '@/lib/utils'

function readFiles(files: FileList): Promise<PhotoFile[]> {
  return Promise.all(Array.from(files).map((f) => new Promise<PhotoFile>((resolve) => {
    const r = new FileReader()
    r.onload = () => resolve({ name: f.name, dataUrl: String(r.result), file: f, mime: f.type })
    r.readAsDataURL(f)
  })))
}

export function AppealModal({ open, onClose, db, setDb, audit, store, retailer }: {
  open: boolean; onClose: () => void; db: Db; setDb: (d: Db) => void; audit: Audit; store: Store; retailer?: Retailer
}) {
  const [response, setResponse] = useState(audit.appeal?.retailerResponse ?? '')
  const [comments, setComments] = useState(audit.appeal?.repComments ?? '')
  const [photos, setPhotos] = useState<PhotoFile[]>([])

  useEffect(() => { if (open) loadPhotos(audit.id).then((e) => setPhotos(e.appeal)) }, [open, audit.id])

  const eligible = !!retailer && retailer.creditGood && retailer.directDebit
  const res = computeScore(audit.criterionScores, db.config, eligible, audit.baseline?.officialTier ?? 'Standard')

  async function submit() {
    const now = new Date().toISOString()
    const merged: Audit = {
      ...audit, status: 'under_appeal',
      appeal: { date: now, retailerResponse: response, repComments: comments, photos: photos.map((p) => p.name) },
    }
    const newDb = updateAudit(db, merged)
    setDb(newDb)
    const recordSaved = await saveAuditRecord(newDb, merged)
    if (!recordSaved) { alert('Local audit record could not be saved.'); return }
    const savedPhotos = await Promise.all(photos.map((photo) => photo.file ? storeEvidence(newDb, merged, photo.file, 'appeal') : Promise.resolve(photo)))
    const finalized: Audit = { ...merged, appeal: { ...merged.appeal!, photos: savedPhotos.filter((photo): photo is PhotoFile => !!photo).map((photo) => photo.name) } }
    const finalDb = updateAudit(newDb, finalized)
    setDb(finalDb)
    const finalSaved = await saveAuditRecord(finalDb, finalized)
    if (!finalSaved) { alert('Appeal photos were recorded but the final record could not be saved. Please retry.'); return }
    onClose()
  }

  return (
    <Dialog open={open} onClose={onClose} title="Retailer Appeal">
      <div className="-mt-2 mb-4 text-sm text-ink-500">
        {store.name} · {fmtDate(audit.date)} · Score {res.composite != null ? res.composite.toFixed(2) : '—'} ({res.tier})
      </div>

      <div className="space-y-4">
        <div>
          <div className="mb-1.5 flex items-center gap-2 text-sm font-semibold text-ink-800">
            <Camera size={15} className="text-ink-400" /> Appeal photos <Badge className="border-ink-200 bg-ink-100 text-ink-500">Optional</Badge>
          </div>
          <label className="flex cursor-pointer flex-col items-center justify-center gap-1 rounded-lg border border-dashed border-ink-300 py-7 text-ink-400 hover:bg-ink-50">
            <Upload size={18} />
            <span className="text-sm">Drop appeal photos here or click to upload</span>
            <input type="file" accept="image/*" multiple className="hidden"
              onChange={async (e) => { if (!e.target.files) return; const added = await readFiles(e.target.files); setPhotos((p) => [...p, ...added]) }} />
          </label>
          {photos.length > 0 && (
            <div className="mt-2 flex flex-wrap gap-2">
              {photos.map((p, i) => (
                <div key={i} className="relative">
                  <img src={p.dataUrl} alt={p.name} className="h-14 w-14 rounded-lg border border-ink-200 object-cover" />
                  <button onClick={() => setPhotos((ps) => ps.filter((_, j) => j !== i))}
                    className="absolute -right-1.5 -top-1.5 flex h-5 w-5 items-center justify-center rounded-full bg-ink-800 text-white"><X size={12} /></button>
                </div>
              ))}
            </div>
          )}
        </div>

        <div>
          <div className="mb-1.5 flex items-center gap-2 text-sm font-semibold text-ink-800">
            Retailer response / context <Badge className="border-ink-200 bg-ink-50 text-ink-500">Paste from retailer</Badge>
          </div>
          <Textarea rows={4} value={response} onChange={(e) => setResponse(e.target.value)}
            placeholder="Paste in the retailer's statement — e.g., large delivery arrived same morning causing temporary floor clutter, flagship SKU on supplier backorder reduced floor share, experienced staff on medical leave day of audit…" />
        </div>

        <div>
          <div className="mb-1.5 flex items-center gap-2 text-sm font-semibold text-ink-800">
            Rep comments <Badge className="border-ink-200 bg-ink-50 text-ink-500">Internal</Badge>
          </div>
          <Textarea rows={3} value={comments} onChange={(e) => setComments(e.target.value)}
            placeholder="Your assessment of the appeal — context you observed, corroborating details, or reasons for skepticism…" />
        </div>

        <Button variant="primary" className="w-full justify-center" onClick={submit}>Review Amendment Request</Button>
      </div>
    </Dialog>
  )
}

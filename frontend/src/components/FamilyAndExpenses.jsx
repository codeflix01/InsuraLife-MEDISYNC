import React, { useEffect, useState } from 'react';
import { IndianRupee, Plus, ShieldCheck, Trash2, Users } from 'lucide-react';
import { fmt, request, stamp } from '../api';

export default function FamilyAndExpenses({ token, busy, run, setNotice }) {
  const [overview, setOverview] = useState(null);
  const [expenses, setExpenses] = useState({ expenses: [], totals: { billed: 0, out_of_pocket: 0, insurance_covered: 0, scheme_covered: 0 } });
  const [memberForm, setMemberForm] = useState({
    full_name: '',
    relationship: 'Parent',
    age: 55,
    blood_group: '',
    conditions_text: '',
    emergency_contact: '',
    guardian_confirmed: true,
    consent_confirmed: true,
  });
  const [expForm, setExpForm] = useState({
    category: 'CONSULTATION',
    title: '',
    facility_name: '',
    amount: '',
    insurance_covered: 0,
    scheme_covered: 0,
  });

  const loadAll = async () => {
    try {
      const [fam, exp] = await Promise.all([
        request('/api/family/overview', {}, token),
        request('/api/expenses', {}, token),
      ]);
      setOverview(fam);
      setExpenses(exp);
    } catch {}
  };

  useEffect(() => {
    loadAll();
  }, [token]);

  const addMember = async (e) => {
    e.preventDefault();
    const out = await run(() =>
      request(
        '/api/family/members',
        {
          method: 'POST',
          body: JSON.stringify({
            ...memberForm,
            age: Number(memberForm.age) || 0,
            conditions: memberForm.conditions_text.split(',').map((s) => s.trim()).filter(Boolean),
          }),
        },
        token
      )
    );
    if (out) {
      setMemberForm({ ...memberForm, full_name: '', conditions_text: '', emergency_contact: '' });
      await loadAll();
      setNotice('Family member profile created with isolated medical record storage.');
    }
  };

  const removeMember = async (id) => {
    const out = await run(() => request(`/api/family/members/${id}`, { method: 'DELETE' }, token));
    if (out) {
      await loadAll();
      setNotice('Family member profile removed.');
    }
  };

  const addExpense = async (e) => {
    e.preventDefault();
    const out = await run(() =>
      request(
        '/api/expenses',
        {
          method: 'POST',
          body: JSON.stringify({
            ...expForm,
            amount: Number(expForm.amount) || 0,
            insurance_covered: Number(expForm.insurance_covered) || 0,
            scheme_covered: Number(expForm.scheme_covered) || 0,
          }),
        },
        token
      )
    );
    if (out) {
      setExpForm({ category: 'CONSULTATION', title: '', facility_name: '', amount: '', insurance_covered: 0, scheme_covered: 0 });
      await loadAll();
      setNotice('Healthcare expense recorded.');
    }
  };

  return (
    <>
      <div className="sectionhead">
        <div className="section-icon"><Users size={21} /></div>
        <div>
          <h2>Family Health Dashboard &amp; Medical Expenses</h2>
          <p>Strict patient-level data isolation, guardian authorization for minors (&lt;18), caregiver permissions, and family out-of-pocket tracking.</p>
        </div>
      </div>

      <div className="stats">
        <div className="statcard">
          <div className="muted small">Family Profiles</div>
          <div className="statvalue">{(overview?.members || []).length}</div>
          <div className="small muted">Isolated dependent records</div>
        </div>
        <div className="statcard">
          <div className="muted small">Total Medical Bills</div>
          <div className="statvalue">{fmt(expenses.totals.billed)}</div>
          <div className="small muted">Logged family healthcare bills</div>
        </div>
        <div className="statcard">
          <div className="muted small">Insurance + Scheme Offset</div>
          <div className="statvalue">{fmt(expenses.totals.insurance_covered + expenses.totals.scheme_covered)}</div>
          <div className="small muted">Recorded coverage offsets</div>
        </div>
        <div className="statcard">
          <div className="muted small">Out-of-Pocket Paid</div>
          <div className="statvalue">{fmt(expenses.totals.out_of_pocket)}</div>
          <div className="small muted">Net family spending</div>
        </div>
      </div>

      <div className="two-cols">
        <form className="panel" onSubmit={addMember}>
          <h3>Add Family Member Profile</h3>
          <div className="inline-form">
            <div>
              <label style={{ marginTop: 0 }}>Full Name</label>
              <input value={memberForm.full_name} onChange={(e) => setMemberForm({ ...memberForm, full_name: e.target.value })} required placeholder="e.g., Meena Devi" />
            </div>
            <div>
              <label style={{ marginTop: 0 }}>Relationship</label>
              <select value={memberForm.relationship} onChange={(e) => setMemberForm({ ...memberForm, relationship: e.target.value })}>
                <option value="Parent">Parent</option>
                <option value="Spouse">Spouse</option>
                <option value="Child">Child</option>
                <option value="Sibling">Sibling</option>
              </select>
            </div>
            <div>
              <label style={{ marginTop: 0 }}>Age</label>
              <input type="number" min="0" max="120" value={memberForm.age} onChange={(e) => setMemberForm({ ...memberForm, age: e.target.value })} />
            </div>
          </div>
          <div className="inline-form">
            <div>
              <label>Blood Group</label>
              <input value={memberForm.blood_group} onChange={(e) => setMemberForm({ ...memberForm, blood_group: e.target.value })} placeholder="O+" />
            </div>
            <div>
              <label>Emergency Phone</label>
              <input value={memberForm.emergency_contact} onChange={(e) => setMemberForm({ ...memberForm, emergency_contact: e.target.value })} placeholder="+91 98XXXXXXXX" />
            </div>
          </div>
          <label>Known Conditions</label>
          <input value={memberForm.conditions_text} onChange={(e) => setMemberForm({ ...memberForm, conditions_text: e.target.value })} placeholder="e.g., Asthma, Diabetes" />
          <label style={{ display: 'flex', alignItems: 'center', gap: 8, cursor: 'pointer' }}>
            <input type="checkbox" checked={memberForm.consent_confirmed} onChange={(e) => setMemberForm({ ...memberForm, consent_confirmed: e.target.checked })} style={{ width: 'auto' }} />
            <span>Confirm explicit patient / legal guardian authorization (required for children &lt;18)</span>
          </label>
          <button type="submit" className="btn full" style={{ marginTop: 12 }} disabled={busy}><Plus size={15} /> Add Family Member</button>
        </form>

        <div className="panel">
          <h3>Family Profiles ({(overview?.members || []).length})</h3>
          {!(overview?.members || []).length ? (
            <p className="small muted">No family members added yet. Add parents, spouse, or children with consent.</p>
          ) : (
            <div className="doclist">
              {overview.members.map((m) => (
                <div key={m.id} className="docrow">
                  <div className="docicon"><Users size={16} /></div>
                  <div>
                    <b>{m.full_name} ({m.relationship}, Age {m.age})</b>
                    <span>
                      {m.is_minor ? 'Minor — Guardian Authorized · ' : ''}
                      {m.blood_group ? `Blood ${m.blood_group} · ` : ''}
                      {(m.conditions || []).join(', ') || 'No chronic conditions logged'}
                    </span>
                  </div>
                  <button type="button" className="icon-del" onClick={() => removeMember(m.id)} title="Remove"><Trash2 size={15} /></button>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      <div className="two-cols">
        <form className="panel" onSubmit={addExpense}>
          <h3>Log Family Healthcare Expense</h3>
          <div className="inline-form">
            <div>
              <label style={{ marginTop: 0 }}>Category</label>
              <select value={expForm.category} onChange={(e) => setExpForm({ ...expForm, category: e.target.value })}>
                <option value="CONSULTATION">OPD Consultation</option>
                <option value="MEDICINES">Medicines / Jan Aushadhi</option>
                <option value="DIAGNOSTICS">Lab / Imaging</option>
                <option value="HOSPITALIZATION">Hospitalization</option>
                <option value="TRANSPORT">Medical Transport</option>
              </select>
            </div>
            <div>
              <label style={{ marginTop: 0 }}>Total Bill (₹)</label>
              <input type="number" min="1" value={expForm.amount} onChange={(e) => setExpForm({ ...expForm, amount: e.target.value })} required />
            </div>
          </div>
          <label>Description</label>
          <input value={expForm.title} onChange={(e) => setExpForm({ ...expForm, title: e.target.value })} required placeholder="e.g., CBC + Fever Consultation" />
          <div className="inline-form">
            <div>
              <label>Insurance Covered (₹)</label>
              <input type="number" min="0" value={expForm.insurance_covered} onChange={(e) => setExpForm({ ...expForm, insurance_covered: e.target.value })} />
            </div>
            <div>
              <label>Govt Scheme Offset (₹)</label>
              <input type="number" min="0" value={expForm.scheme_covered} onChange={(e) => setExpForm({ ...expForm, scheme_covered: e.target.value })} />
            </div>
          </div>
          <button type="submit" className="btn full" style={{ marginTop: 12 }} disabled={busy}><IndianRupee size={15} /> Save Expense</button>
        </form>

        <div className="panel">
          <h3>Expense Ledger ({expenses.expenses.length})</h3>
          {!expenses.expenses.length ? (
            <p className="small muted">No expenses recorded yet.</p>
          ) : (
            <div className="doclist">
              {expenses.expenses.slice(0, 8).map((ex) => (
                <div key={ex.id} className="docrow">
                  <div className="docicon"><IndianRupee size={16} /></div>
                  <div>
                    <b>{ex.title} ({ex.category})</b>
                    <span>{ex.expense_date} · Bill {fmt(ex.amount)} · OOP {fmt(ex.out_of_pocket)}</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>
    </>
  );
}

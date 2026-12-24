namespace Visibility
abbrev Payload := List UInt8
abbrev Observation := List Nat × Payload
def trace (e p h b c l : Bool) (id : Nat) (bytes : Payload) : Observation :=
  if e && p && h && b then
    if !c || !l then ([], []) else ([id], bytes)
  else ([], [])
theorem exactTrace (e p h b c l : Bool) (id : Nat) (bytes : Payload) :
    trace e p h b c l id bytes =
      (if e && p && h && b && c && l then ([id], bytes) else ([], [])) := by
  cases e <;> cases p <;> cases h <;> cases b <;> cases c <;> cases l <;> rfl
theorem exactCount (e p h b c l : Bool) (id : Nat) (bytes : Payload) :
    (trace e p h b c l id bytes).1.length =
      (if e && p && h && b && c && l then 1 else 0) := by
  rw [exactTrace]
  split <;> rfl
theorem emptyStillRead (id : Nat) :
    trace true true true true true true id [] ≠ ([], []) := by
  intro eq
  have bad : [id] = [] := congrArg Prod.fst eq
  cases bad
#print axioms exactTrace
#print axioms exactCount
#print axioms emptyStillRead
end Visibility

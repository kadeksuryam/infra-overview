/** Generic CRUD form state — extracted from the repetitive add/edit/cancel
 * pattern that every settings tab used inline.
 *
 * Usage:
 *   const form = useCrudForm<MyFormState>(emptyState);
 *   form.startAdd();
 *   form.startEdit(id, existingValues);
 *   form.cancel();
 *   form.isOpen, form.isEditing, form.editingId, form.values, form.setValues
 */
import { useCallback, useState } from "react";

interface CrudFormReturn<T> {
  /** Current form values */
  values: T;
  /** Update form values */
  setValues: React.Dispatch<React.SetStateAction<T>>;
  /** Whether the form panel is open (adding or editing) */
  isOpen: boolean;
  /** Whether we're editing an existing item (vs adding new) */
  isEditing: boolean;
  /** The ID being edited, or null */
  editingId: number | null;
  /** Open the form for a new item */
  startAdd: () => void;
  /** Open the form to edit an existing item */
  startEdit: (id: number, values: T) => void;
  /** Close the form */
  cancel: () => void;
  /** Toggle: if open → cancel, if closed → startAdd */
  toggle: () => void;
}

export function useCrudForm<T>(empty: T): CrudFormReturn<T> {
  const [values, setValues] = useState<T>(empty);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [adding, setAdding] = useState(false);

  const startAdd = useCallback(() => {
    setValues(empty);
    setEditingId(null);
    setAdding(true);
  }, [empty]);

  const startEdit = useCallback((id: number, vals: T) => {
    setValues(vals);
    setEditingId(id);
    setAdding(false);
  }, []);

  const cancel = useCallback(() => {
    setAdding(false);
    setEditingId(null);
  }, []);

  const toggle = useCallback(() => {
    if (adding || editingId !== null) cancel();
    else startAdd();
  }, [adding, editingId, cancel, startAdd]);

  return {
    values,
    setValues,
    isOpen: adding || editingId !== null,
    isEditing: editingId !== null,
    editingId,
    startAdd,
    startEdit,
    cancel,
    toggle,
  };
}

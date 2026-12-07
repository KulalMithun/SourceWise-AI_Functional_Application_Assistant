import React, { useState } from "react";

interface OrderLineInput {
  sku: string;
  qty: number;
}

export function SalesOrderForm({ orderId }: { orderId: string }) {
  const [lines] = useState<OrderLineInput[]>([]);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit() {
    if (lines.length === 0) {
      setError("Add at least one line item before submitting.");
      return;
    }
    setSubmitting(true);
    setError(null);
    const response = await fetch(`/erp/v1/sales-orders/${orderId}/submit`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ lines }),
    });
    if (!response.ok) {
      setError("Credit limit or stock reservation validation failed.");
    }
    setSubmitting(false);
  }

  return (
    <form onSubmit={(e) => { e.preventDefault(); void handleSubmit(); }}>
      <button type="submit" disabled={submitting}>
        Submit Sales Order
      </button>
      {error && <p role="alert">{error}</p>}
    </form>
  );
}

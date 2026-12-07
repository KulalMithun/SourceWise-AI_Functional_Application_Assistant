package com.northstar.billing;

import org.springframework.security.access.prepost.PreAuthorize;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping("/api/billing/invoices")
public class BillingWebhookController {

    @PostMapping("/{invoiceId}/sync-erp")
    @PreAuthorize("hasRole('FINANCE_MANAGER')")
    public String syncInvoiceToLedger(@PathVariable String invoiceId) {
        return "SYNCED:" + invoiceId;
    }
}

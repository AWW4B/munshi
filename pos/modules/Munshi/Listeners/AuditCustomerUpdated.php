<?php

namespace Modules\Munshi\Listeners;

use App\Events\CustomerAfterUpdatedEvent;
use Modules\Munshi\Services\AuditLogService;

class AuditCustomerUpdated
{
    public function __construct( private AuditLogService $auditLog ) {}

    public function handle( CustomerAfterUpdatedEvent $event ): void
    {
        $this->auditLog->record( 'customer.updated', 'customer', $event->customer->id, [ 'credit_limit_amount' => (string) $event->customer->credit_limit_amount, 'owed_amount' => (string) $event->customer->owed_amount ] );
    }
}

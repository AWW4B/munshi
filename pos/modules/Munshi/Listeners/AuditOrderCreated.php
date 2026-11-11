<?php

namespace Modules\Munshi\Listeners;

use App\Events\OrderAfterCreatedEvent;
use Modules\Munshi\Services\AuditLogService;

class AuditOrderCreated
{
    public function __construct( private AuditLogService $auditLog ) {}

    public function handle( OrderAfterCreatedEvent $event ): void
    {
        $this->auditLog->record( 'order.created', 'order', $event->order->id, AuditLogService::orderSnapshot( $event->order ) );
    }
}

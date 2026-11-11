<?php

namespace Modules\Munshi\Listeners;

use App\Events\OrderAfterDeletedEvent;
use Modules\Munshi\Services\AuditLogService;

class AuditOrderDeleted
{
    public function __construct( private AuditLogService $auditLog ) {}

    public function handle( OrderAfterDeletedEvent $event ): void
    {
        $this->auditLog->record( 'order.deleted', 'order', $event->order->id, AuditLogService::orderSnapshot( $event->order ) );
    }
}

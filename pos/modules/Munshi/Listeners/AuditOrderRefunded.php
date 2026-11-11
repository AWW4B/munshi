<?php

namespace Modules\Munshi\Listeners;

use App\Events\OrderAfterRefundedEvent;
use Modules\Munshi\Services\AuditLogService;

class AuditOrderRefunded
{
    public function __construct( private AuditLogService $auditLog ) {}

    public function handle( OrderAfterRefundedEvent $event ): void
    {
        $this->auditLog->record( 'order.refunded', 'order', $event->order->id, [ 'code' => $event->order->code, 'refund_id' => $event->orderRefund->id, 'refund_total' => (string) $event->orderRefund->total ] );
    }
}

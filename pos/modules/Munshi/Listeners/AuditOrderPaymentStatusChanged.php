<?php

namespace Modules\Munshi\Listeners;

use App\Events\OrderAfterPaymentStatusChangedEvent;
use Modules\Munshi\Services\AuditLogService;

class AuditOrderPaymentStatusChanged
{
    public function __construct( private AuditLogService $auditLog ) {}

    public function handle( OrderAfterPaymentStatusChangedEvent $event ): void
    {
        $this->auditLog->record( 'order.payment_status_changed', 'order', $event->order->id, [ 'code' => $event->order->code, 'from' => $event->previous, 'to' => $event->new ] );
    }
}

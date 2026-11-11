<?php

namespace Modules\Munshi\Listeners;

use App\Events\ProductAfterUpdatedEvent;
use Modules\Munshi\Services\AuditLogService;

class AuditProductUpdated
{
    public function __construct( private AuditLogService $auditLog ) {}

    public function handle( ProductAfterUpdatedEvent $event ): void
    {
        $this->auditLog->record( 'product.updated', 'product', $event->product->id, [ 'sku' => $event->product->sku, 'name' => $event->product->name ] );
    }
}

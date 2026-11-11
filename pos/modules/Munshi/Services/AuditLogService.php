<?php

namespace Modules\Munshi\Services;

use Illuminate\Support\Facades\Auth;
use Illuminate\Support\Facades\DB;
use Modules\Munshi\Models\AuditLogEntry;

/**
 * Append-only audit trail. Each entry stores the hash of the previous one,
 * so editing or deleting any row breaks the chain and is detected by verify().
 */
class AuditLogService
{
    public const GENESIS_HASH = '0000000000000000000000000000000000000000000000000000000000000000';

    /**
     * @param array<string, scalar|null> $payload
     */
    public function record( string $action, string $entityType, ?int $entityId, array $payload = [] ): AuditLogEntry
    {
        return DB::transaction( function () use ( $action, $entityType, $entityId, $payload ) {
            $previous = AuditLogEntry::query()->orderByDesc( 'id' )->lockForUpdate()->first();

            $entry = new AuditLogEntry( [
                'occurred_at' => now()->format( 'Y-m-d H:i:s' ),
                'actor_id' => Auth::id(),
                'action' => $action,
                'entity_type' => $entityType,
                'entity_id' => $entityId,
                'payload' => json_encode( $payload, JSON_UNESCAPED_UNICODE | JSON_THROW_ON_ERROR ),
                'prev_hash' => $previous?->hash ?? self::GENESIS_HASH,
            ] );

            $entry->hash = $this->hashOf( $entry );
            $entry->save();

            return $entry;
        } );
    }

    /**
     * The order fields recorded for every order-level audit action. Accepts an Order
     * model or the plain object NexoPOS dispatches with OrderAfterDeletedEvent.
     *
     * @return array<string, scalar|null>
     */
    public static function orderSnapshot( object $order ): array
    {
        return [
            'code' => $order->code,
            'total' => (string) $order->total,
            'payment_status' => $order->payment_status,
            'customer_id' => $order->customer_id,
        ];
    }

    /**
     * Walk the chain in insertion order.
     *
     * @return array{valid: bool, checked: int, broken_at: int|null}
     */
    public function verify(): array
    {
        $expectedPrevious = self::GENESIS_HASH;
        $checked = 0;

        foreach ( AuditLogEntry::query()->orderBy( 'id' )->lazyById( 500 ) as $entry ) {
            if ( $entry->prev_hash !== $expectedPrevious || $entry->hash !== $this->hashOf( $entry ) ) {
                return [ 'valid' => false, 'checked' => $checked, 'broken_at' => $entry->id ];
            }

            $expectedPrevious = $entry->hash;
            $checked++;
        }

        return [ 'valid' => true, 'checked' => $checked, 'broken_at' => null ];
    }

    private function hashOf( AuditLogEntry $entry ): string
    {
        return hash( 'sha256', implode( '|', [
            $entry->prev_hash,
            $entry->occurred_at,
            (string) $entry->actor_id,
            $entry->action,
            $entry->entity_type,
            (string) $entry->entity_id,
            $entry->payload,
        ] ) );
    }
}

<?php

namespace Modules\Munshi\Tests\Feature;

use App\Classes\Schema;
use Illuminate\Support\Facades\DB;
use Modules\Munshi\Models\AuditLogEntry;
use Modules\Munshi\Services\AuditLogService;
use Tests\TestCase;

final class AuditLogTest extends TestCase
{
    protected function setUp(): void
    {
        parent::setUp();

        Schema::dropIfExists( 'munshi_audit_log' );
        ( require __DIR__ . '/../../Migrations/CreateMunshiAuditLogTable.php' )->up();
    }

    public function test_entries_form_a_valid_hash_chain(): void
    {
        $service = app( AuditLogService::class );

        $first = $service->record( 'order.created', 'order', 1, [ 'total' => '100.00' ] );
        $second = $service->record( 'order.deleted', 'order', 1, [] );

        $this->assertSame( AuditLogService::GENESIS_HASH, $first->prev_hash );
        $this->assertSame( $first->hash, $second->prev_hash );
        $this->assertSame( [ 'valid' => true, 'checked' => 2, 'broken_at' => null ], $service->verify() );
    }

    public function test_tampered_payload_is_detected(): void
    {
        $service = app( AuditLogService::class );
        $service->record( 'order.created', 'order', 1, [ 'total' => '100.00' ] );
        $tampered = $service->record( 'order.created', 'order', 2, [ 'total' => '50.00' ] );
        $service->record( 'order.created', 'order', 3, [ 'total' => '75.00' ] );

        DB::table( ( new AuditLogEntry )->getTable() )
            ->where( 'id', $tampered->id )
            ->update( [ 'payload' => json_encode( [ 'total' => '5.00' ] ) ] );

        $result = $service->verify();

        $this->assertFalse( $result[ 'valid' ] );
        $this->assertSame( $tampered->id, $result[ 'broken_at' ] );
    }

    public function test_order_snapshot_accepts_the_plain_object_from_order_deletion(): void
    {
        $snapshot = AuditLogService::orderSnapshot( (object) [ 'code' => 'A-1', 'total' => 12.5, 'payment_status' => 'unpaid', 'customer_id' => 7 ] );

        $this->assertSame( [ 'code' => 'A-1', 'total' => '12.5', 'payment_status' => 'unpaid', 'customer_id' => 7 ], $snapshot );
    }

    public function test_deleted_entry_is_detected(): void
    {
        $service = app( AuditLogService::class );
        $service->record( 'a', 'order', 1 );
        $removed = $service->record( 'b', 'order', 2 );
        $service->record( 'c', 'order', 3 );

        AuditLogEntry::query()->whereKey( $removed->id )->delete();

        $this->assertFalse( $service->verify()[ 'valid' ] );
    }
}

<?php

use App\Classes\Schema;
use Illuminate\Database\Migrations\Migration;
use Illuminate\Database\Schema\Blueprint;

return new class extends Migration
{
    public function up(): void
    {
        Schema::createIfMissing( 'munshi_audit_log', function ( Blueprint $table ) {
            $table->bigIncrements( 'id' );
            $table->dateTime( 'occurred_at' );
            $table->unsignedBigInteger( 'actor_id' )->nullable();
            $table->string( 'action', 64 );
            $table->string( 'entity_type', 64 );
            $table->unsignedBigInteger( 'entity_id' )->nullable();
            $table->text( 'payload' );
            $table->char( 'prev_hash', 64 );
            $table->char( 'hash', 64 );
            $table->index( [ 'entity_type', 'entity_id' ] );
            $table->index( 'occurred_at' );
        } );
    }

    public function down(): void
    {
        Schema::dropIfExists( 'munshi_audit_log' );
    }
};

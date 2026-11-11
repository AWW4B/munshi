<?php

namespace Modules\Munshi\Console\Commands;

use Illuminate\Console\Command;
use Modules\Munshi\Services\AuditLogService;

class VerifyAuditLogCommand extends Command
{
    protected $signature = 'munshi:audit-verify';

    protected $description = 'Verify that the Munshi audit trail hash chain is intact.';

    public function handle( AuditLogService $auditLog ): int
    {
        $result = $auditLog->verify();

        if ( ! $result[ 'valid' ] ) {
            $this->error( sprintf( 'Audit chain broken at entry #%d after %d valid entries.', $result[ 'broken_at' ], $result[ 'checked' ] ) );

            return self::FAILURE;
        }

        $this->info( sprintf( 'Audit chain intact (%d entries).', $result[ 'checked' ] ) );

        return self::SUCCESS;
    }
}

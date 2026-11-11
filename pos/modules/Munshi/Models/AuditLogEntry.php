<?php

namespace Modules\Munshi\Models;

use App\Models\NsModel;

/**
 * One row of the append-only, hash-chained audit trail.
 *
 * @property int      $id
 * @property string   $occurred_at
 * @property int|null $actor_id
 * @property string   $action
 * @property string   $entity_type
 * @property int|null $entity_id
 * @property string   $payload
 * @property string   $prev_hash
 * @property string   $hash
 */
class AuditLogEntry extends NsModel
{
    protected $table = 'munshi_audit_log';

    public $timestamps = false;

    protected $guarded = [];
}

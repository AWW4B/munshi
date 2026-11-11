<?php

namespace Modules\Munshi\Console\Commands;

use App\Models\Customer;
use App\Models\Product;
use App\Models\Role;
use App\Services\OrdersService;
use Illuminate\Console\Command;
use Illuminate\Support\Facades\Auth;

/**
 * Creates unpaid and partially paid sales spread over the last 90 days through
 * NexoPOS's own OrdersService, so demo and test shops have receivables to age.
 */
class SeedCreditSalesCommand extends Command
{
    protected $signature = 'munshi:seed-credit-sales {--count=12 : Number of credit sales to create}';

    protected $description = 'Create demo credit sales (unpaid and partially paid) for receivables and ageing.';

    public function handle( OrdersService $ordersService ): int
    {
        if ( app()->environment( 'production' ) ) {
            $this->error( 'Refusing to seed demo sales in production.' );

            return self::FAILURE;
        }

        Auth::loginUsingId( Role::namespace( 'admin' )->users->first()->id );
        ns()->option->set( 'ns_orders_allow_unpaid', 'yes' );
        ns()->option->set( 'ns_orders_allow_partial', 'yes' );

        $customers = Customer::query()->limit( 6 )->get();
        $products = Product::with( 'unit_quantities' )->where( 'type', '!=', 'grouped' )->get();

        if ( $customers->isEmpty() || $products->isEmpty() ) {
            $this->error( 'Seed customers and products first (php artisan ns:reset --mode=wipe_plus_grocery).' );

            return self::FAILURE;
        }

        $count = max( 1, (int) $this->option( 'count' ) );

        for ( $index = 0; $index < $count; $index++ ) {
            $lines = $products->random( 2 )->map( function ( Product $product ) use ( $index ) {
                $unit = $product->unit_quantities->first();

                return [
                    'product_id' => $product->id,
                    'quantity' => 2 + ( $index % 4 ),
                    'unit_price' => $unit->sale_price,
                    'unit_quantity_id' => $unit->id,
                ];
            } )->values();

            $subtotal = $lines->sum( fn ( array $line ) => $line[ 'unit_price' ] * $line[ 'quantity' ] );
            $paid = $index % 3 === 0 ? round( $subtotal * 0.4, 2 ) : 0;

            $ordersService->create( [
                'customer_id' => $customers[ $index % $customers->count() ]->id,
                'type' => [ 'identifier' => 'takeaway' ],
                'created_at' => now()->subDays( ( $index * 8 ) % 90 )->format( 'Y-m-d H:i:s' ),
                'subtotal' => $subtotal,
                'products' => $lines->all(),
                'payments' => $paid > 0 ? [ [ 'identifier' => 'cash-payment', 'value' => $paid ] ] : [],
            ] );
        }

        $this->info( sprintf( 'Created %d credit sales.', $count ) );

        return self::SUCCESS;
    }
}

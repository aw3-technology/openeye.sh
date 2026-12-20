import { ChevronLeft, ChevronRight, Receipt } from "lucide-react";
import type { useCreditTransactions } from "@/hooks/useCredits";
import { Card } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";

interface TransactionHistoryProps {
  transactions: ReturnType<typeof useCreditTransactions>;
  txPage: number;
  setTxPage: React.Dispatch<React.SetStateAction<number>>;
  /** Unused: Cred reports only whether another page follows. */
  pageSize?: number;
}

export function TransactionHistory({
  transactions,
  txPage,
  setTxPage,
}: TransactionHistoryProps) {
  // Cred gives no total, only whether another page follows.
  const rows = transactions.data?.data ?? [];
  const hasMore = transactions.data?.has_more === true;

  return (
    <div>
      <div className="mb-3 flex items-center justify-between">
        <h2 className="text-lg font-medium">Transaction History</h2>
        <Receipt className="h-4 w-4 text-muted-foreground" aria-hidden />
      </div>
      <Card>
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Date</TableHead>
              <TableHead>Type</TableHead>
              <TableHead>Description</TableHead>
              <TableHead className="text-right">Amount</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((tx) => (
              <TableRow key={tx.id}>
                <TableCell className="text-xs tabular-nums">
                  {new Date(tx.created_at).toLocaleDateString()}
                </TableCell>
                <TableCell className="text-xs">
                  <Badge
                    variant={
                      tx.type === "purchase"
                        ? "default"
                        : tx.type === "refund"
                          ? "secondary"
                          : tx.type === "bonus"
                            ? "secondary"
                            : "outline"
                    }
                    className="text-[10px]"
                  >
                    {tx.type}
                  </Badge>
                </TableCell>
                <TableCell className="text-xs">{tx.reason ?? tx.description}</TableCell>
                <TableCell
                  className={`text-right text-xs tabular-nums font-medium ${
                    tx.amount > 0 ? "text-green-600" : "text-red-500"
                  }`}
                >
                  {tx.amount > 0 ? "+" : ""}
                  {tx.amount}
                </TableCell>
              </TableRow>
            ))}
            {transactions.isLoading && (
              <TableRow>
                <TableCell colSpan={4} className="text-center text-sm text-muted-foreground">
                  Loading...
                </TableCell>
              </TableRow>
            )}
            {transactions.isError && (
              <TableRow>
                <TableCell colSpan={4} className="text-center text-sm text-destructive">
                  Failed to load transactions.
                </TableCell>
              </TableRow>
            )}
            {!transactions.isLoading &&
              !transactions.isError &&
              rows.length === 0 && (
                <TableRow>
                  <TableCell colSpan={4} className="text-center text-sm text-muted-foreground">
                    No transactions yet.
                  </TableCell>
                </TableRow>
              )}
          </TableBody>
        </Table>
        {(txPage > 0 || hasMore) && (
          <div className="flex items-center justify-end gap-2 border-t px-4 py-2">
            <Button
              variant="ghost"
              size="icon"
              className="h-8 w-8"
              disabled={txPage === 0}
              onClick={() => setTxPage((p) => p - 1)}
              aria-label="Previous page"
            >
              <ChevronLeft className="h-4 w-4" />
            </Button>
            <span
              className="text-xs text-muted-foreground"
              aria-label={`Page ${txPage + 1}`}
            >
              Page {txPage + 1}
            </span>
            <Button
              variant="ghost"
              size="icon"
              className="h-8 w-8"
              disabled={!hasMore}
              onClick={() => setTxPage((p) => p + 1)}
              aria-label="Next page"
            >
              <ChevronRight className="h-4 w-4" />
            </Button>
          </div>
        )}
      </Card>
    </div>
  );
}

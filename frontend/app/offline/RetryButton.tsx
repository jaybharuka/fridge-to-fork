'use client';

import { Button } from '@/components/ui/Button';

export function RetryButton() {
  return <Button variant="secondary" onClick={() => window.location.reload()}>Try again</Button>;
}

import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import App from './App';

describe('App shell', () => {
  it('renders the application title as the main heading', () => {
    // The shell loads the actor list on mount; keep it pending so no real network is used.
    vi.stubGlobal(
      'fetch',
      vi.fn<typeof fetch>(() => new Promise<Response>(() => {})),
    );
    render(<App />);

    expect(screen.getByRole('heading', { level: 1, name: '딜러 월별 정산' })).toBeInTheDocument();
    expect(screen.getByRole('main')).toBeInTheDocument();
  });
});

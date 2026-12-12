import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import App from './App';

describe('App shell', () => {
  it('renders the application title as the main heading', () => {
    render(<App />);

    expect(screen.getByRole('heading', { level: 1, name: '딜러 월별 정산' })).toBeInTheDocument();
    expect(screen.getByRole('main')).toBeInTheDocument();
  });
});

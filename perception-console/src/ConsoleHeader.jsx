import React from 'react';
import { ChevronDown } from 'lucide-react';
import wordmark from './wordmark.webp';
import { mainDestinations, toolDestinations } from './console-navigation.js';

export function ConsoleHeader({ current }) {
  const toolActive = toolDestinations.some(({ path }) => path === current);

  function closeOnEscape(event) {
    if (event.key !== 'Escape' || !event.currentTarget.open) return;
    event.preventDefault();
    event.currentTarget.open = false;
    event.currentTarget.firstElementChild.focus();
  }

  function closeOnBlur(event) {
    if (!event.currentTarget.contains(event.relatedTarget)) event.currentTarget.open = false;
  }

  return <header className="console-header">
    <a className="console-skip" href="#console-content">Skip to content</a>
    <div className="console-header-inner">
      <a className="console-brand" href="/" aria-label="Robot Buildworks home">
        <img className="brand-wordmark" src={wordmark} alt="" />
      </a>
      <nav className="console-nav" aria-label="Operator console">
        {mainDestinations.map(({ path, href, label }) =>
          <a key={path} href={href ?? path} aria-current={current === path ? 'page' : undefined}>{label}</a>)}
      </nav>
      <details className="console-tools" data-current={toolActive || undefined} onBlur={closeOnBlur} onKeyDown={closeOnEscape}>
        <summary>Tools <ChevronDown size={15} aria-hidden="true" /></summary>
        <nav className="console-tools-menu" aria-label="Console tools">
          {toolDestinations.map(({ path, label }) =>
            <a key={path} href={path} aria-current={current === path ? 'page' : undefined}>{label}</a>)}
        </nav>
      </details>
    </div>
  </header>;
}

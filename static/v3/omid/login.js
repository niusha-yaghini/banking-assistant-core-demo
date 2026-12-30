'use strict';

// The two OmidBank fronts use the same seeded particle layout and pointer coordinates.
function createLoginMotion(dialog) {
  const screen = dialog.querySelector('.welcome-screen');
  const particles = screen.querySelector('.login-particles');
  const tint = screen.querySelector('.login-tint');
  const reduced = matchMedia('(prefers-reduced-motion: reduce)');
  const finePointer = matchMedia('(pointer: fine)');
  let seed = 7;
  const random = () => (seed = (seed * 9301 + 49297) % 233280) / 233280;
  for (let i = 0; i < 26; i++) {
    const dot = document.createElement('span');
    const size = 1.5 + random() * 3.5;
    dot.style.left = random() * 100 + '%';
    dot.style.top = random() * 100 + '%';
    dot.style.setProperty('--size', size + 'px');
    dot.style.setProperty('--dx', (random() * 80 - 40) + 'px');
    dot.style.setProperty('--dy', (-40 - random() * 90) + 'px');
    dot.style.setProperty('--opacity', (.35 + random() * .5).toFixed(2));
    dot.style.animationDuration = (10 + random() * 14).toFixed(1) + 's';
    dot.style.animationDelay = (-random() * 20).toFixed(1) + 's';
    particles.append(dot);
  }

  let frame = 0;
  function reset() {
    cancelAnimationFrame(frame);
    delete screen.dataset.pointer;
    screen.style.removeProperty('--mx');
    screen.style.removeProperty('--my');
    tint.classList.remove('active');
  }
  screen.addEventListener('pointermove', event => {
    if (event.pointerType === 'touch' || !finePointer.matches || reduced.matches ||
        screen.classList.contains('leaving')) return;
    cancelAnimationFrame(frame);
    frame = requestAnimationFrame(() => {
      const bounds = screen.getBoundingClientRect();
      if (!bounds.width || !bounds.height) return;
      const x = event.clientX - bounds.left, y = event.clientY - bounds.top;
      screen.style.setProperty('--px', x + 'px');
      screen.style.setProperty('--py', y + 'px');
      screen.style.setProperty('--mx', (2 * x / bounds.width - 1).toFixed(3));
      screen.style.setProperty('--my', (2 * y / bounds.height - 1).toFixed(3));
      screen.dataset.pointer = 'on';
    });
  });
  for (const card of screen.querySelectorAll('.card-stack > [data-design]')) {
    card.addEventListener('pointerenter', event => {
      if (event.pointerType === 'touch' || !finePointer.matches || reduced.matches) return;
      tint.dataset.design = card.dataset.design;
      tint.classList.add('active');
    });
    card.addEventListener('pointerleave', () => tint.classList.remove('active'));
  }
  screen.addEventListener('pointerleave', reset);
  screen.addEventListener('pointercancel', reset);
  dialog.addEventListener('close', reset);
  window.addEventListener('blur', reset);
  reduced.addEventListener('change', reset);
  finePointer.addEventListener('change', reset);

  return async function exit() {
    if (reduced.matches || document.hidden) return;
    screen.classList.add('leaving');
    await new Promise(resolve => setTimeout(resolve, 900));
  };
}

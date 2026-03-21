/**
 * Gas Absorption Solver - Interactive UI Module
 * Handles sidebar navigation, form validation, and interactive features
 */

// ============================================================================
// SIDEBAR TOGGLE
// ============================================================================

document.addEventListener('DOMContentLoaded', function() {
    const sidebarToggle = document.getElementById('sidebarToggle');
    const sidebar = document.querySelector('.sidebar');
    const wrapper = document.querySelector('.wrapper');
    
    if (sidebarToggle) {
        sidebarToggle.addEventListener('click', function() {
            sidebar.classList.toggle('active');
            wrapper.classList.toggle('sidebar-open');
        });
    }
    
    // Close sidebar when a link is clicked on mobile
    const sidebarLinks = document.querySelectorAll('.sidebar .nav-link');
    sidebarLinks.forEach(link => {
        link.addEventListener('click', function() {
            if (window.innerWidth <= 768) {
                sidebar.classList.remove('active');
                wrapper.classList.remove('sidebar-open');
            }
        });
    });

    // Highlight active navigation link
    updateActiveNavLink();
});

// ============================================================================
// ACTIVE NAVIGATION LINK HIGHLIGHTING
// ============================================================================

function updateActiveNavLink() {
    const currentPath = window.location.pathname;
    const navLinks = document.querySelectorAll('.nav-link');
    
    navLinks.forEach(link => {
        const href = link.getAttribute('href');
        if (href === currentPath) {
            link.classList.add('active');
        } else {
            link.classList.remove('active');
        }
    });
}

// ============================================================================
// FORM VALIDATION
// ============================================================================

function validateAbsorptionForm() {
    const form = document.getElementById('absorptionForm');
    if (!form) return true;

    const y0 = parseFloat(document.getElementById('y0').value);
    const ytarget = parseFloat(document.getElementById('ytarget').value);
    const G = parseFloat(document.getElementById('G').value);
    const L = parseFloat(document.getElementById('L').value);
    const m = parseFloat(document.getElementById('m').value);

    const validationAlert = document.getElementById('validationAlert');
    const validationMessage = document.getElementById('validationMessage');

    let errors = [];

    // Validation rules
    if (isNaN(y0) || y0 < 0 || y0 > 1) {
        errors.push('y₀ must be between 0 and 1');
    }
    if (isNaN(ytarget) || ytarget < 0 || ytarget > 1) {
        errors.push('y_target must be between 0 and 1');
    }
    if (ytarget >= y0) {
        errors.push('y_target must be less than y₀ for absorption to occur');
    }
    if (isNaN(G) || G <= 0) {
        errors.push('Gas flow rate (G\') must be a positive number');
    }
    if (isNaN(L) || L <= 0) {
        errors.push('Liquid flow rate (L\') must be a positive number');
    }
    if (isNaN(m) || m <= 0) {
        errors.push('Equilibrium slope (m) must be a positive number');
    }

    if (errors.length > 0) {
        if (validationAlert) {
            validationMessage.textContent = errors.join(' • ');
            validationAlert.classList.remove('d-none');
        }
        return false;
    } else {
        if (validationAlert) {
            validationAlert.classList.add('d-none');
        }
        return true;
    }
}

// ============================================================================
// REAL-TIME INPUT VALIDATION
// ============================================================================

document.addEventListener('DOMContentLoaded', function() {
    const form = document.getElementById('absorptionForm');
    if (!form) return;

    const inputs = form.querySelectorAll('input[type="number"], select');
    
    inputs.forEach(input => {
        input.addEventListener('change', validateAbsorptionForm);
        input.addEventListener('blur', function() {
            this.classList.remove('is-invalid');
        });
    });

    // Form submission handler
    form.addEventListener('submit', function(e) {
        e.preventDefault();

        if (!validateAbsorptionForm()) {
            return;
        }

        // Show loading overlay
        const loadingOverlay = document.getElementById('loadingOverlay');
        if (loadingOverlay) {
            loadingOverlay.classList.add('active');
        }

        // Submit form
        setTimeout(() => {
            form.submit();
        }, 500);
    });
});

// ============================================================================
// RESPONSIVE FORM ADJUSTMENTS
// ============================================================================

window.addEventListener('resize', function() {
    updateFormLayout();
});

function updateFormLayout() {
    const width = window.innerWidth;
    const inputs = document.querySelectorAll('.form-control, .form-select');
    
    inputs.forEach(input => {
        if (width <= 576) {
            input.style.minHeight = '44px'; // Larger touch targets on mobile
        }
    });
}

// Call on page load
document.addEventListener('DOMContentLoaded', updateFormLayout);

// ============================================================================
// TOOLTIP INITIALIZATION
// ============================================================================

document.addEventListener('DOMContentLoaded', function() {
    // Bootstrap tooltip initialization
    const tooltipTriggerList = [].slice.call(document.querySelectorAll('[data-bs-toggle="tooltip"]'));
    tooltipTriggerList.map(function(tooltipTriggerEl) {
        return new bootstrap.Tooltip(tooltipTriggerEl);
    });
});

// ============================================================================
// SMOOTH SCROLL FOR ANCHORS
// ============================================================================

document.addEventListener('DOMContentLoaded', function() {
    document.querySelectorAll('a[href^="#"]').forEach(anchor => {
        anchor.addEventListener('click', function(e) {
            e.preventDefault();
            const target = document.querySelector(this.getAttribute('href'));
            if (target) {
                target.scrollIntoView({
                    behavior: 'smooth',
                    block: 'start'
                });
            }
        });
    });
});

// ============================================================================
// LOADING STATE MANAGEMENT
// ============================================================================

function showLoadingOverlay(message = 'Processing...') {
    const overlay = document.getElementById('loadingOverlay');
    if (overlay) {
        document.querySelector('.spinner-text').textContent = message;
        overlay.classList.add('active');
    }
}

function hideLoadingOverlay() {
    const overlay = document.getElementById('loadingOverlay');
    if (overlay) {
        overlay.classList.remove('active');
    }
}

// ============================================================================
// KEYBOARD SHORTCUTS
// ============================================================================

document.addEventListener('keydown', function(e) {
    // Alt + C = Go to Calculate
    if (e.altKey && e.key === 'c') {
        window.location.href = '/calculate';
    }
    // Alt + H = Go to Home
    if (e.altKey && e.key === 'h') {
        window.location.href = '/';
    }
    // Alt + T = Go to Theory
    if (e.altKey && e.key === 't') {
        window.location.href = '/theory';
    }
});

// ============================================================================
// ACCESSIBILITY IMPROVEMENTS
// ============================================================================

document.addEventListener('DOMContentLoaded', function() {
    // Add aria-labels to buttons
    const buttons = document.querySelectorAll('.btn');
    buttons.forEach(btn => {
        if (!btn.getAttribute('aria-label')) {
            const text = btn.textContent.trim();
            if (text) {
                btn.setAttribute('aria-label', text);
            }
        }
    });

    // Add role to cards
    const cards = document.querySelectorAll('.card');
    cards.forEach(card => {
        if (!card.getAttribute('role')) {
            card.setAttribute('role', 'article');
        }
    });
});

// ============================================================================
// PERFORMANCE OPTIMIZATION
// ============================================================================

// Debounce function for resize events
function debounce(func, wait) {
    let timeout;
    return function executedFunction(...args) {
        const later = () => {
            clearTimeout(timeout);
            func(...args);
        };
        clearTimeout(timeout);
        timeout = setTimeout(later, wait);
    };
}

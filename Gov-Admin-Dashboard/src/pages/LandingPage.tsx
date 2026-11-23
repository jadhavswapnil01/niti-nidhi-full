import { Link } from 'react-router-dom';
import { Button } from '@/components/ui/button';
import {
  Building2,
  Home,
  Shield,
  FileCheck,
  Users,
  Phone,
  MapPin,
  ArrowRight,
  CheckCircle,
  Globe,
} from 'lucide-react';

export function LandingPage() {
  return (
    <div className="min-h-screen bg-background">
      {/* Hero Section */}
      <header className="relative overflow-hidden">
        <div className="absolute inset-0 bg-gradient-to-br from-primary via-navy-light to-primary opacity-95" />
        <div className="absolute inset-0">
          <div className="absolute inset-0 opacity-10">
            <svg className="w-full h-full" xmlns="http://www.w3.org/2000/svg">
              <defs>
                <pattern id="heroGrid" width="60" height="60" patternUnits="userSpaceOnUse">
                  <path d="M 60 0 L 0 0 0 60" fill="none" stroke="currentColor" strokeWidth="0.5" />
                </pattern>
              </defs>
              <rect width="100%" height="100%" fill="url(#heroGrid)" className="text-primary-foreground" />
            </svg>
          </div>
        </div>
        
        <nav className="relative z-10 container mx-auto px-4 py-4 sm:px-6 sm:py-6">
          <div className="flex items-center justify-between gap-3">
            <div className="flex min-w-0 items-center gap-3">
              <img src="/logo.svg" alt="" className="h-10 w-10 rounded-xl ring-1 ring-white/20" />
              <div>
                <span className="font-bold text-xl text-primary-foreground">NitiNidhi</span>
                <span className="block text-xs text-primary-foreground/70">Viksit Bharat 2047</span>
              </div>
            </div>
            {/* phones: one sign-in button (the two portal links do not fit next to the logo) */}
            <Button variant="ghost" className="shrink-0 border border-primary-foreground/30 text-primary-foreground hover:bg-primary-foreground/10 sm:hidden" asChild>
              <Link to="/login">Sign in</Link>
            </Button>
            <div className="hidden items-center gap-4 sm:flex">
              <Button variant="ghost" className="text-primary-foreground hover:bg-primary-foreground/10" asChild>
                <Link to="/gram-panchayat">Gram Panchayat</Link>
              </Button>
              <Button variant="ghost" className="text-primary-foreground hover:bg-primary-foreground/10" asChild>
                <Link to="/zilla-parishad">Zilla Parishad</Link>
              </Button>
            </div>
          </div>
        </nav>

        <div className="relative z-10 container mx-auto px-4 py-14 text-center sm:px-6 sm:py-24">
          <div className="mb-6 inline-flex items-center gap-2 rounded-full bg-accent/20 px-4 py-2 text-accent sm:mb-8">
            <Shield className="h-4 w-4" />
            <span className="text-sm font-medium">EDAI Project</span>
          </div>

          <h1 className="mb-4 text-4xl font-bold tracking-tight text-primary-foreground sm:mb-6 sm:text-5xl md:text-7xl">
            Digital & Inclusive
            <span className="block text-accent">Governance</span>
          </h1>

          <p className="mx-auto mb-8 max-w-2xl text-base text-primary-foreground/80 sm:mb-12 sm:text-xl">
            Bridging the digital divide with accessible governance solutions.
            Voice-assisted, multilingual, and designed for every citizen of India.
          </p>

          <div className="flex flex-col sm:flex-row gap-4 justify-center">
            <Button size="lg" className="bg-accent hover:bg-accent/90 text-accent-foreground text-lg px-8" asChild>
              <Link to="/gram-panchayat">
                <Home className="mr-2 h-5 w-5" />
                Gram Panchayat Portal
              </Link>
            </Button>
            <Button
              size="lg"
              className="bg-primary-foreground/10 text-primary-foreground border border-primary-foreground/30 hover:bg-primary-foreground/10 text-lg px-8"
              asChild
            >
              <Link to="/zilla-parishad">
                <Building2 className="mr-2 h-5 w-5" />
                Zilla Parishad Portal
              </Link>
            </Button>

          </div>
        </div>

        <div className="absolute bottom-0 left-0 right-0 h-24 bg-gradient-to-t from-background to-transparent" />
      </header>

      {/* Features Section */}
      <section className="container mx-auto px-4 py-14 sm:px-6 sm:py-24">
        <div className="mb-10 text-center sm:mb-16">
          <h2 className="mb-4 text-2xl font-bold sm:text-3xl md:text-4xl">Empowering Every Citizen</h2>
          <p className="mx-auto max-w-2xl text-base text-muted-foreground sm:text-lg">
            Comprehensive governance solutions designed for accessibility and transparency
          </p>
        </div>

        <div className="grid grid-cols-1 gap-4 sm:gap-8 md:grid-cols-2 lg:grid-cols-3">
          {[
            {
              icon: FileCheck,
              title: 'Blockchain Documents',
              description: 'Secure, verifiable digital documents with tamper-proof blockchain technology.',
              color: 'bg-success/10 text-success',
            },
            {
              icon: Phone,
              title: 'Voice-Assisted Access',
              description: 'IVR and voice commands for citizens with low literacy or no smartphones.',
              color: 'bg-accent/10 text-accent',
            },
            {
              icon: MapPin,
              title: 'Location-Based Services',
              description: 'Real-time complaint tracking and regional analysis with interactive maps.',
              color: 'bg-primary/10 text-primary',
            },
            {
              icon: Users,
              title: 'Women Empowerment',
              description: 'Dedicated job portals and opportunities for women in government services.',
              color: 'bg-warning/10 text-warning',
            },
            {
              icon: Shield,
              title: 'Transparent Grievance',
              description: 'Multi-channel complaint system with automatic escalation and tracking.',
              color: 'bg-destructive/10 text-destructive',
            },
            {
              icon: Globe,
              title: 'Multilingual Support',
              description: 'Access services in regional languages with audio guidance.',
              color: 'bg-navy-light/10 text-navy-light',
            },
          ].map((feature, index) => (
            <div
              key={index}
              className="group rounded-2xl border border-border bg-card p-5 transition-all duration-300 hover:border-accent/30 hover:shadow-lg sm:p-8"
            >
              <div className={`mb-4 inline-flex rounded-xl p-3 sm:mb-6 sm:p-4 ${feature.color}`}>
                <feature.icon className="h-7 w-7 sm:h-8 sm:w-8" />
              </div>
              <h3 className="mb-2 text-lg font-semibold sm:mb-3 sm:text-xl">{feature.title}</h3>
              <p className="text-muted-foreground">{feature.description}</p>
            </div>
          ))}
        </div>
      </section>

      {/* Portal Selection */}
      <section className="bg-muted/50 py-14 sm:py-24">
        <div className="container mx-auto px-4 sm:px-6">
          <div className="mb-10 text-center sm:mb-16">
            <h2 className="mb-4 text-2xl font-bold sm:text-3xl md:text-4xl">Choose Your Portal</h2>
            <p className="text-base text-muted-foreground sm:text-lg">
              Access the dashboard tailored to your administrative level
            </p>
          </div>

          <div className="mx-auto grid max-w-4xl grid-cols-1 gap-4 sm:gap-8 md:grid-cols-2">
            <Link
              to="/gram-panchayat"
              className="group relative overflow-hidden rounded-2xl bg-gradient-to-br from-forest to-success p-6 text-success-foreground hover:shadow-xl sm:p-8 transition-all duration-300"
            >
              <div className="relative z-10">
                <div className="inline-flex p-4 rounded-xl bg-success-foreground/20 mb-6">
                  <Home className="h-10 w-10" />
                </div>
                <h3 className="mb-3 text-xl font-bold sm:text-2xl">Gram Panchayat</h3>
                <p className="text-success-foreground/80 mb-6">
                  Village-level administration for rural complaint management, document issuance, and community services.
                </p>
                <ul className="space-y-2 mb-6">
                  {['Local Complaint Management', 'Document Issuance', 'Bulk Calling Campaigns', 'Scheme Distribution'].map((item) => (
                    <li key={item} className="flex items-center gap-2 text-sm">
                      <CheckCircle className="h-4 w-4" />
                      {item}
                    </li>
                  ))}
                </ul>
                <div className="flex items-center gap-2 font-semibold">
                  Enter Portal <ArrowRight className="h-5 w-5 group-hover:translate-x-2 transition-transform" />
                </div>
              </div>
              <div className="absolute -bottom-8 -right-8 h-32 w-32 rounded-full bg-success-foreground/10" />
            </Link>

            <Link
              to="/zilla-parishad"
              className="group relative overflow-hidden rounded-2xl bg-gradient-to-br from-primary to-navy-light p-6 text-primary-foreground hover:shadow-xl sm:p-8 transition-all duration-300"
            >
              <div className="relative z-10">
                <div className="inline-flex p-4 rounded-xl bg-primary-foreground/20 mb-6">
                  <Building2 className="h-10 w-10" />
                </div>
                <h3 className="mb-3 text-xl font-bold sm:text-2xl">Zilla Parishad</h3>
                <p className="text-primary-foreground/80 mb-6">
                  District-level administration with oversight of all Gram Panchayats and regional governance.
                </p>
                <ul className="space-y-2 mb-6">
                  {['District-wide Analytics', 'Escalation Management', 'Scheme Uploading', 'Regional Overview'].map((item) => (
                    <li key={item} className="flex items-center gap-2 text-sm">
                      <CheckCircle className="h-4 w-4" />
                      {item}
                    </li>
                  ))}
                </ul>
                <div className="flex items-center gap-2 font-semibold">
                  Enter Portal <ArrowRight className="h-5 w-5 group-hover:translate-x-2 transition-transform" />
                </div>
              </div>
              <div className="absolute -bottom-8 -right-8 h-32 w-32 rounded-full bg-primary-foreground/10" />
            </Link>
          </div>
        </div>
      </section>

      {/* Footer */}
      <footer className="border-t border-border py-8 sm:py-12">
        <div className="container mx-auto px-4 sm:px-6">
          <div className="flex flex-col md:flex-row items-center justify-between gap-4">
            <div className="flex items-center gap-3">
              <img src="/logo.svg" alt="" className="h-10 w-10 rounded-xl" />
              <div>
                <span className="font-bold text-foreground">NitiNidhi</span>
                <span className="block text-xs text-muted-foreground">Viksit Bharat Challenge 2047</span>
              </div>
            </div>
            <p className="text-sm text-muted-foreground">
              EDAI Project
            </p>
          </div>
        </div>
      </footer>
    </div>
  );
}
